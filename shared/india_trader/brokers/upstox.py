"""Upstox API v2 adapter (free developer API, historical candles & order routing)."""

from __future__ import annotations

import urllib.parse
from datetime import timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

UPSTOX_API = "https://api.upstox.com/v2"
UPSTOX_HFT = "https://api-hft.upstox.com/v2"

INTERVAL_MAP = {
    "1m": "1minute",
    "30m": "30minute",
    "1d": "day",
}


class UpstoxAdapter(BrokerAdapter):
    name = "upstox"

    def _headers(self) -> dict[str, str]:
        tok = get_secret(self.cfg, "upstox", "access_token")
        if not tok:
            raise RuntimeError("Upstox UPSTOX_ACCESS_TOKEN is missing.")
        return {"Authorization": f"Bearer {tok}"}

    def auth_status(self) -> dict[str, Any]:
        key = get_secret(self.cfg, "upstox", "api_key")
        tok = get_secret(self.cfg, "upstox", "access_token")
        redirect = self.cfg.get("brokers", {}).get("upstox", {}).get("redirect_uri", "http://127.0.0.1:8080/callback")
        login_url = (
            f"{UPSTOX_API}/login/authorization/dialog?response_type=code&client_id={urllib.parse.quote(key)}"
            f"&redirect_uri={urllib.parse.quote(redirect)}"
            if key
            else ""
        )
        return {
            "broker": self.name,
            "configured": bool(key),
            "token_present": bool(tok),
            "daily_login_url": login_url,
        }

    def get_quote(self, symbol: str, exchange: str = "NSE", instrument_key: str = "") -> dict[str, Any]:
        ikey = instrument_key or symbol
        url = f"{UPSTOX_API}/market-quote/quotes?instrument_key={urllib.parse.quote(ikey)}"
        res = http_json(url, headers=self._headers())
        row = next(iter((res.get("data") or {}).values()), {})
        ohlc = row.get("ohlc") or {}
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "instrument_key": ikey,
            "ltp": row.get("last_price"),
            "open": ohlc.get("open"),
            "high": ohlc.get("high"),
            "low": ohlc.get("low"),
            "close": ohlc.get("close"),
            "volume": row.get("volume"),
            "upper_circuit": row.get("upper_circuit_limit"),
            "lower_circuit": row.get("lower_circuit_limit"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "1m",
        days: int = 5,
        exchange: str = "NSE",
        instrument_key: str = "",
    ) -> list[dict[str, Any]]:
        ikey = urllib.parse.quote(instrument_key or symbol)
        u_int = INTERVAL_MAP.get(interval, "1minute")
        to_date = now_ist().date().isoformat()
        from_date = (now_ist().date() - timedelta(days=days)).isoformat()
        url = f"{UPSTOX_API}/historical-candle/{ikey}/{u_int}/{to_date}/{from_date}"
        res = http_json(url, headers=self._headers())
        raw_candles = (res.get("data") or {}).get("candles") or []
        candles: list[dict[str, Any]] = []
        for c in reversed(raw_candles):  # Upstox returns newest-first
            ts, o, h, low_px, cl, vol = c[:6]
            candles.append({
                "timestamp": str(ts),
                "open": float(o),
                "high": float(h),
                "low": float(low_px),
                "close": float(cl),
                "volume": int(vol),
            })
        return candles

    def place_order(self, order: OrderRequest, confirm_token: str | None = None, instrument_key: str = "") -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        product_map = {"MIS": "I", "CNC": "D", "NRML": "D"}
        payload = {
            "quantity": order.qty,
            "product": product_map.get(order.product.upper(), "I"),
            "validity": "DAY",
            "price": order.price,
            "tag": order.tag,
            "instrument_token": instrument_key or order.symbol,
            "order_type": order.order_type.upper(),
            "transaction_type": order.side.upper(),
            "disclosed_quantity": 0,
            "trigger_price": order.trigger_price,
            "is_amo": False,
        }
        return http_json(f"{UPSTOX_HFT}/order/place", method="POST", headers=self._headers(), payload=payload)
