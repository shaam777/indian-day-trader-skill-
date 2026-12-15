"""CLI INR position sizer with MIS leverage and NSE F&O lot-size rounding."""

from __future__ import annotations

import argparse
import sqlite3
import sys
import urllib.error
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.brokers.paper import PaperLedger
from india_trader.config import load_config
from india_trader.nse_client import NSEBlockedError, NSEClient
from india_trader.risk import size_position


def main() -> None:
    parser = argparse.ArgumentParser(description="Size an Indian Equity or F&O position in INR.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--entry", type=float, required=True)
    parser.add_argument("--stop", type=float, required=True)
    parser.add_argument("--segment", default="EQ_MIS", choices=["EQ_MIS", "EQ_CNC", "FUT", "OPT"])
    parser.add_argument("--capital", type=float, default=0.0, help="Override capital INR")
    parser.add_argument("--risk-pct", type=float, default=0.0, help="Override risk %% per trade")
    parser.add_argument("--leverage", type=float, default=0.0, help="Override margin leverage")
    parser.add_argument("--lot-size", type=int, default=0, help="Override F&O lot size")
    args = parser.parse_args()

    cfg = load_config()
    warnings: list[str] = []
    capital = args.capital
    if capital <= 0:
        try:
            ledger = PaperLedger(cfg["ledger_path"], cfg["capital_inr"])
            capital = float(ledger.get_summary()["cash_balance_inr"])
        except (OSError, sqlite3.Error, ValueError) as exc:
            warnings.append(f"Could not read paper ledger balance ({exc}); using config capital_inr.")
            capital = float(cfg.get("capital_inr", 100000.0))

    risk_pct = args.risk_pct if args.risk_pct > 0 else float(cfg.get("max_risk_per_trade_pct", 1.0))
    if args.leverage > 0:
        leverage = args.leverage
    elif args.segment == "EQ_MIS":
        leverage = float(cfg.get("default_mis_leverage", 5.0))
    else:
        leverage = 1.0

    lot_size = args.lot_size
    if lot_size <= 0 and args.segment in ("FUT", "OPT"):
        try:
            lots = NSEClient(cache_dir=cfg.get("cache_dir")).get_fno_lot_sizes()
            lot_size = lots.get(args.symbol.upper(), 1)
        except (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, OSError, ValueError) as exc:
            warnings.append(f"Could not fetch F&O lot size ({exc}); defaulting to 1.")
            lot_size = 1
    lot_size = max(1, lot_size)

    sizing = size_position(
        capital_inr=capital,
        entry_price=args.entry,
        stop_price=args.stop,
        risk_pct=risk_pct,
        leverage=leverage,
        lot_size=lot_size,
    )
    sizing["symbol"] = args.symbol.upper()
    sizing["segment"] = args.segment
    sizing["capital_inr"] = round(capital, 2)
    sizing["leverage_used"] = leverage
    sizing["warnings"] = warnings
    print_json(sizing)


if __name__ == "__main__":
    main()
