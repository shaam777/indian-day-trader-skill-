"""Indian financial news aggregator (Google News India RSS, Yahoo Finance, ET, Moneycontrol, Livemint)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

from .ist_clock import IST

DEFAULT_RSS_FEEDS: dict[str, str] = {
    "et_markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "et_stocks": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "moneycontrol_markets": "https://www.moneycontrol.com/rss/marketreports.xml",
    "livemint_markets": "https://www.livemint.com/rss/markets",
}

NEWS_ERRORS = (urllib.error.URLError, urllib.error.HTTPError, ET.ParseError, json.JSONDecodeError, OSError, ValueError)


def _parse_rss(url: str, source: str, limit: int = 10, keywords: list[str] | None = None, timeout: int = 12) -> list[dict[str, Any]]:
    needles = [k.lower() for k in (keywords or []) if k]
    items: list[dict[str, Any]] = []
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; IndiaTraderSkill/0.1)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)

    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = (item.findtext("description") or "").strip()
        haystack = f"{title} {desc}".lower()
        if needles and not any(n in haystack for n in needles):
            continue
        items.append({"source": source, "title": title, "pub_date": pub_date, "link": link})
        if len(items) >= limit:
            break
    return items


def fetch_google_news_india(query: str, limit: int = 10, timeout: int = 12) -> list[dict[str, Any]]:
    """Fetch India-localized Google News RSS headlines for a stock or topic."""
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    )
    try:
        return _parse_rss(url, source="google_news_india", limit=limit, timeout=timeout)
    except NEWS_ERRORS as exc:
        return [{"source": "google_news_india", "error": str(exc)}]


def fetch_yahoo_symbol_news(symbol: str, exchange: str = "NSE", limit: int = 10, timeout: int = 12) -> list[dict[str, Any]]:
    """Fetch Yahoo Finance news items for a .NS/.BO ticker."""
    suffix = ".BO" if exchange.upper() == "BSE" else ".NS"
    yf_sym = symbol.upper() if "." in symbol else f"{symbol.upper()}{suffix}"
    url = f"https://query1.finance.yahoo.com/v1/finance/search?q={urllib.parse.quote(yf_sym)}&newsCount={limit}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        out: list[dict[str, Any]] = []
        for n in (data.get("news") or [])[:limit]:
            ts = n.get("providerPublishTime")
            pub = datetime.fromtimestamp(ts, tz=IST).isoformat() if ts else ""
            out.append({
                "source": f"yahoo:{n.get('publisher', 'news')}",
                "title": n.get("title", ""),
                "pub_date": pub,
                "link": n.get("link", ""),
            })
        return out
    except NEWS_ERRORS as exc:
        return [{"source": "yahoo_news", "error": str(exc)}]


def fetch_rss_headlines(
    feeds: dict[str, str] | None = None,
    keywords: list[str] | None = None,
    limit_per_feed: int = 10,
    timeout: int = 12,
) -> list[dict[str, Any]]:
    """Fetch and optionally keyword-filter headlines from Indian market RSS feeds."""
    selected = feeds or DEFAULT_RSS_FEEDS
    items: list[dict[str, Any]] = []
    for source, url in selected.items():
        try:
            items.extend(_parse_rss(url, source=source, limit=limit_per_feed, keywords=keywords, timeout=timeout))
        except NEWS_ERRORS as exc:
            items.append({"source": source, "error": str(exc)})
    return items
