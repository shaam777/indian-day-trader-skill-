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
from india_trader.brokers import get_broker_adapter
from india_trader.brokers.paper import PaperLedger
from india_trader.config import load_config
from india_trader.risk import run_pre_trade_risk_check


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-trade Indian risk and exchange compliance check.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--exchange", default="NSE")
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

    broker_quote: dict | None = None
    if not args.skip_nse:
        try:
            adapter = get_broker_adapter(cfg)
            if adapter.name != "yahoo_fallback":
                broker_quote = adapter.get_quote(args.symbol, exchange=args.exchange)
        except (RuntimeError, ValueError, OSError):
            broker_quote = None

    verdict = run_pre_trade_risk_check(
        cfg,
        symbol=args.symbol,
        segment=args.segment,
        product=args.product,
        side=args.side,
        qty=args.qty,
        entry_price=args.entry,
        stop_price=args.stop,
        target_price=args.target,
        today_net_pnl_inr=float(summary["today"]["net_pnl"] or 0.0),
        open_positions_count=len(summary["open_positions"]),
        lot_size=args.lot_size,
        skip_nse=args.skip_nse,
        broker_quote=broker_quote,
    )
    print_json(verdict)


if __name__ == "__main__":
    main()
