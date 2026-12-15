"""CLI fetcher for NSE corporate announcements and Indian financial news feeds."""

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
from india_trader.rss_news import fetch_google_news_india, fetch_rss_headlines, fetch_yahoo_symbol_news

NSE_ERRORS = (urllib.error.URLError, urllib.error.HTTPError, NSEBlockedError, json.JSONDecodeError, ValueError, OSError)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch NSE corporate announcements and Indian news RSS.")
    parser.add_argument("--symbol", default="", help="Optional NSE symbol filter")
    parser.add_argument("--exchange", default="NSE")
    parser.add_argument("--keywords", default="", help="Comma-separated RSS keywords")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    cfg = load_config()
    nse = NSEClient(cache_dir=cfg.get("cache_dir"))
    sym = args.symbol.strip().upper()
    warnings: list[str] = []

    company_name: str | None = None
    if sym:
        try:
            company_name = nse.get_company_name(sym)
        except NSE_ERRORS as exc:
            warnings.append(f"Could not resolve company name from EQUITY_L.csv: {exc}")

    announcements: list[dict] = []
    ann_note: str | None = None
    try:
        raw = nse.get_corporate_announcements(sym or None)
        for item in raw[: args.limit]:
            announcements.append({
                "symbol": item.get("symbol"),
                "desc": item.get("desc"),
                "date": item.get("an_dt"),
                "subject": item.get("attchmntText") or item.get("sm_name"),
                "attachment": item.get("attchmntFile"),
            })
    except NSE_ERRORS as exc:
        ann_note = f"NSE JSON endpoint blocked/unavailable ({exc}); using Google News India, Yahoo & market RSS feeds."

    kw_list = [k.strip() for k in args.keywords.split(",") if k.strip()]
    if sym and sym.lower() not in [k.lower() for k in kw_list]:
        kw_list.append(sym)
    if company_name:
        short_name = company_name.replace(" Limited", "").replace(" Ltd.", "").replace(" Ltd", "").strip()
        if short_name and short_name.lower() not in [k.lower() for k in kw_list]:
            kw_list.append(short_name)

    ticker_news: list[dict] = []
    if sym:
        query = f'"{company_name}" OR {sym} NSE stock' if company_name else f"{sym} NSE stock"
        ticker_news.extend(fetch_google_news_india(query, limit=args.limit))
        ticker_news.extend(fetch_yahoo_symbol_news(sym, exchange=args.exchange, limit=args.limit))

    rss_headlines = fetch_rss_headlines(keywords=kw_list or None, limit_per_feed=args.limit)
    print_json({
        "symbol": sym or None,
        "company_name": company_name,
        "nse_announcements": announcements,
        "nse_announcements_note": ann_note,
        "warnings": warnings,
        "ticker_news": ticker_news[: args.limit * 2],
        "rss_headlines": rss_headlines[: args.limit * 2],
    })


if __name__ == "__main__":
    main()
