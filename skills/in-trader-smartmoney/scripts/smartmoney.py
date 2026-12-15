"""CLI tracker for SEBI PIT insider trades, NSE Bulk/Block deals, and FII/DII flows."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

for _p in (Path(__file__).resolve().parents[3] / "shared", Path(__file__).resolve().parents[2] / "shared", Path.home() / ".india-trader" / "shared"):
    if _p.is_dir():
        sys.path.append(str(_p))
        break

from india_trader._cli_helper import print_json
from india_trader.config import load_config
from india_trader.nse_client import NSEBlockedError, NSEClient

NSE_ERRORS = (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, json.JSONDecodeError, ValueError, OSError)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch SEBI PIT insider deals, Bulk/Block deals, and FII/DII activity.")
    parser.add_argument("--symbol", default="", help="Optional NSE symbol filter for PIT insider trades")
    parser.add_argument("--limit", type=int, default=15)
    args = parser.parse_args()

    cfg = load_config()
    nse = NSEClient(cache_dir=cfg.get("cache_dir"))
    out: dict = {"symbol": args.symbol.upper() if args.symbol else None}

    try:
        pit = nse.get_insider_trading_pit(args.symbol or None)
        out["sebi_pit_insider_trades"] = pit[: args.limit]
    except NSE_ERRORS as exc:
        out["sebi_pit_error"] = str(exc)

    try:
        deals = nse.get_bulk_block_deals()
        bulk = deals.get("BULK_DEALS_DATA", deals.get("data", [])) if isinstance(deals, dict) else []
        block = deals.get("BLOCK_DEALS_DATA", []) if isinstance(deals, dict) else []
        if args.symbol:
            sym = args.symbol.upper()
            bulk = [d for d in bulk if str(d.get("Symbol") or d.get("symbol") or "").upper() == sym]
            block = [d for d in block if str(d.get("Symbol") or d.get("symbol") or "").upper() == sym]
        out["bulk_deals"] = bulk[: args.limit]
        out["block_deals"] = block[: args.limit]
    except NSE_ERRORS as exc:
        out["bulk_block_error"] = str(exc)

    try:
        out["fii_dii_activity"] = nse.get_fii_dii_activity()
    except NSE_ERRORS as exc:
        out["fii_dii_error"] = str(exc)

    print_json(out)


if __name__ == "__main__":
    main()
