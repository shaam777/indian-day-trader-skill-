"""CLI analyst for NSE quarterly results, shareholding, and corporate actions."""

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
    parser = argparse.ArgumentParser(description="Inspect NSE financial results, shareholding, and corporate actions.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    cfg = load_config()
    nse = NSEClient(cache_dir=cfg.get("cache_dir"))
    sym = args.symbol.upper()

    out: dict = {"symbol": sym}
    try:
        out["financial_results"] = nse.get_financial_results(sym)[: args.limit]
    except NSE_ERRORS as exc:
        out["financial_results_error"] = str(exc)

    try:
        out["shareholding_patterns"] = nse.get_shareholding_patterns(sym)[: args.limit]
    except NSE_ERRORS as exc:
        out["shareholding_error"] = str(exc)

    try:
        out["corporate_actions"] = nse.get_corporate_actions(sym)[: args.limit]
    except NSE_ERRORS as exc:
        out["corporate_actions_error"] = str(exc)

    print_json(out)


if __name__ == "__main__":
    main()
