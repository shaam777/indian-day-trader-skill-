"""CLI alert manager and IST NSE/BSE market session status tool."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import uuid
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers import get_broker_adapter
from india_trader.config import expand_path, load_config
from india_trader.ist_clock import get_market_status, now_ist


def _load_alerts(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _save_alerts(path: Path, alerts: list[dict]) -> None:
    path.write_text(json.dumps(alerts, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="IST market clock and watchlist price alerts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show current IST market session & MIS cutoff countdown")
    sub.add_parser("list", help="List configured price alerts")

    p_add = sub.add_parser("add", help="Add a new price alert")
    p_add.add_argument("--symbol", required=True)
    p_add.add_argument("--exchange", default="NSE")
    p_add.add_argument("--direction", required=True, choices=["ABOVE", "BELOW"])
    p_add.add_argument("--price", type=float, required=True)
    p_add.add_argument("--note", default="")

    p_del = sub.add_parser("remove", help="Remove an alert by id")
    p_del.add_argument("--id", required=True)

    sub.add_parser("check", help="Evaluate all active alerts against current quotes")
    args = parser.parse_args()

    cfg = load_config()
    alerts_path = expand_path(cfg.get("alerts_path", "~/.india-trader/alerts.json"))

    if args.cmd == "status":
        print_json(get_market_status(mis_cutoff=cfg.get("mis_square_off_ist", "15:15"), cache_dir=cfg.get("cache_dir")))
        return

    alerts = _load_alerts(alerts_path)

    if args.cmd == "list":
        print_json({"alerts_path": str(alerts_path), "alerts": alerts})
        return

    if args.cmd == "add":
        item = {
            "id": uuid.uuid4().hex[:8],
            "symbol": args.symbol.upper(),
            "exchange": args.exchange.upper(),
            "direction": args.direction,
            "price": args.price,
            "note": args.note,
            "created_at": now_ist().isoformat(),
            "triggered": False,
        }
        alerts.append(item)
        _save_alerts(alerts_path, alerts)
        print_json({"added": item})
        return

    if args.cmd == "remove":
        kept = [a for a in alerts if a.get("id") != args.id]
        _save_alerts(alerts_path, kept)
        print_json({"removed_id": args.id, "remaining": len(kept)})
        return

    if args.cmd == "check":
        adapter = get_broker_adapter(cfg)
        triggered: list[dict] = []
        for alert in alerts:
            if alert.get("triggered"):
                continue
            try:
                q = adapter.get_quote(alert["symbol"], exchange=alert.get("exchange", "NSE"))
                ltp = q.get("ltp")
                if ltp is None:
                    continue
                hit = (
                    (alert["direction"] == "ABOVE" and float(ltp) >= float(alert["price"]))
                    or (alert["direction"] == "BELOW" and float(ltp) <= float(alert["price"]))
                )
                if hit:
                    alert["triggered"] = True
                    alert["triggered_ltp"] = ltp
                    alert["triggered_at"] = now_ist().isoformat()
                    triggered.append(alert)
            except (urllib.error.URLError, urllib.error.HTTPError, RuntimeError, ValueError, OSError) as exc:
                alert["last_error"] = str(exc)
        _save_alerts(alerts_path, alerts)
        print_json({
            "market_status": get_market_status(mis_cutoff=cfg.get("mis_square_off_ist", "15:15"), cache_dir=cfg.get("cache_dir")),
            "newly_triggered": triggered,
            "active_count": sum(1 for a in alerts if not a.get("triggered")),
        })


if __name__ == "__main__":
    main()
