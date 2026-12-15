"""Zero-auth Yahoo Finance fallback for NSE (.NS), BSE (.BO), and Indian indices."""

from __future__ import annotations

import urllib.parse
from datetime import datetime
from typing import Any

from ..ist_clock import IST
from .base import BrokerAdapter, OrderRequest, http_json

INDEX_MAP = {
    "NIFTY": "^NSEI",
    "NIFTY 50": "^NSEI",
    "NIFTY50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "NIFTY BANK": "^NSEBANK",
    "SENSEX": "^BSESN",
    "INDIAVIX": "^INDIAVIX",
}

INTERVAL_TO_RANGE = {
    "1m": "5d",
    "2m": "5d",
    "5m": "60d",
    "15m": "60d",
    "30m": "60d",
    "60m": "730d",
    "1h": "730d",
    "1d": "5y",
}


def to_yahoo_symbol(symbol: str, exchange: str = "NSE") -> str:
    clean = symbol.strip().upper()
    if clean in INDEX_MAP:
        return INDEX_MAP[clean]
    if clean.startswith("^") or clean.endswith(".NS") or clean.endswith(".BO"):
        return clean
    suffix = ".BO" if exchange.upper() == "BSE" else ".NS"
    return f"{clean}{suffix}"


class YahooFallbackAdapter(BrokerAdapter):
    """Read-only Yahoo Finance chart/quote adapter for quick prototyping."""

    name = "yahoo_fallback"

    def auth_status(self) -> dict[str, Any]:
        return {
            "broker": self.name,
            "configured": True,
            "token_present": True,
            "note": "Read-only public Yahoo Finance fallback (.NS/.BO). Not suitable for live execution.",
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
    ) -> list[dict[str, Any]]:
        yf_sym = urllib.parse.quote(to_yahoo_symbol(symbol, exchange))
        rng = f"{days}d" if days in (1, 5) else INTERVAL_TO_RANGE.get(interval, "60d")
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{yf_sym}"
            f"?interval={urllib.parse.quote(interval)}&range={urllib.parse.quote(rng)}"
        )
        data = http_json(url)
        result = data.get("chart", {}).get("result", [])
        if not result:
            return []
        block = result[0]
        timestamps = block.get("timestamp", []) or []
        quote = (block.get("indicators", {}).get("quote") or [{}])[0]
        opens = quote.get("open", [])
        highs = quote.get("high", [])
        lows = quote.get("low", [])
        closes = quote.get("close", [])
        volumes = quote.get("volume", [])

        candles: list[dict[str, Any]] = []
        for idx, ts in enumerate(timestamps):
            o, h, low_px, c = opens[idx], highs[idx], lows[idx], closes[idx]
            if None in (o, h, low_px, c):
                continue
            dt = datetime.fromtimestamp(ts, tz=IST)
            candles.append({
                "timestamp": dt.isoformat(),
                "open": round(float(o), 4),
                "high": round(float(h), 4),
                "low": round(float(low_px), 4),
                "close": round(float(c), 4),
                "volume": int(volumes[idx] or 0),
            })
        return candles

    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict[str, Any]:
        candles = self.get_historical_candles(symbol, interval="1m", days=1, exchange=exchange)
        if not candles:
            candles = self.get_historical_candles(symbol, interval="1d", days=5, exchange=exchange)
        last = candles[-1] if candles else {}
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "yahoo_symbol": to_yahoo_symbol(symbol, exchange),
            "ltp": last.get("close"),
            "timestamp": last.get("timestamp"),
            "source": self.name,
        }

    def place_order(self, order: OrderRequest, confirm_token: str | None = None) -> dict[str, Any]:
        raise NotImplementedError("YahooFallbackAdapter is read-only; use PaperLedger for paper trades.")
