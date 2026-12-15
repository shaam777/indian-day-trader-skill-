"""CLI pre-trade risk & SEBI/NSE compliance validator."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers.paper import PaperLedger
from india_trader.config import load_config
from india_trader.nse_client import NSEClient
from india_trader.risk import evaluate_trade_risk


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-trade Indian risk and exchange compliance check.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    parser.add_argument("--product", default="MIS", choices=["MIS", "CNC", "NRML"])
    parser.add_argument("--side", default="BUY", choices=["BUY", "SELL"])
    parser.add_argument("--qty", type=int, required=True)
    parser.add_argument("--entry", type=float, required=True)
    parser.add_argument("--stop", type=float, required=True)
    parser.add_argument("--target", type=float, required=True)
    parser.add_argument("--lot-size", type=int, default=1)
    parser.add_argument("--skip-nse", action="store_true", help="Skip live NSE quote/ban lookup")
    args = parser.parse_args()

    cfg = load_config()
    ledger = PaperLedger(cfg["ledger_path"], cfg["capital_inr"])
    summary = ledger.get_summary()
    today_net = float(summary["today"]["net_pnl"] or 0.0)
    open_cnt = len(summary["open_positions"])

    series = "EQ"
    surv = ""
    upper_c = None
    lower_c = None
    in_ban = False
    lot_size = args.lot_size
    nse_warnings: list[str] = []

    if not args.skip_nse:
        nse = NSEClient(cache_dir=cfg.get("cache_dir"))
        try:
            q = nse.get_equity_quote(args.symbol)
            info = q.get("quote", {}).get("info", {})
            price_info = q.get("quote", {}).get("priceInfo", {})
            sec_info = q.get("quote", {}).get("securityInfo", {})
            series = info.get("series") or sec_info.get("series") or "EQ"
            surv = str(sec_info.get("surveillance", {}).get("surv") or "")
            upper_c = float(price_info["upperCP"]) if price_info.get("upperCP") else None
            lower_c = float(price_info["lowerCP"]) if price_info.get("lowerCP") else None
        except Exception as exc:
            nse_warnings.append(f"Could not fetch live NSE quote metadata: {exc}")

        if args.segment in ("FUT", "OPT"):
            try:
                in_ban = args.symbol.upper() in set(nse.get_fno_ban_list())
                if lot_size <= 1:
                    lot_size = nse.get_fno_lot_sizes().get(args.symbol.upper(), 1)
            except Exception as exc:
                nse_warnings.append(f"Could not fetch NSE F&O ban/lot list: {exc}")

    verdict = evaluate_trade_risk(
        cfg,
        symbol=args.symbol,
        segment=args.segment,
        product=args.product,
        side=args.side,
        qty=args.qty,
        entry_price=args.entry,
        stop_price=args.stop,
        target_price=args.target,
        today_net_pnl_inr=today_net,
        open_positions_count=open_cnt,
        series=series,
        surveillance_stage=surv,
        upper_circuit=upper_c,
        lower_circuit=lower_c,
        in_fno_ban=in_ban,
        lot_size=lot_size,
    )
    verdict["warnings"].extend(nse_warnings)
    print_json(verdict)


if __name__ == "__main__":
    main()
