"""Groww Trading API v1 adapter (quotes, historical intraday candles, and order routing)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import IST, now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

GROWW_API = "https://api.groww.in/v1"

INTERVAL_MINUTES = {
    "1m": "1",
    "5m": "5",
    "10m": "10",
    "15m": "15",
    "30m": "30",
    "60m": "60",
    "1h": "60",
    "1d": "1440",
}


def generate_totp(secret_b32: str, for_time: int | None = None, interval: int = 30) -> str:
    """Compute a 6-digit RFC 6238 TOTP code using Python stdlib only."""
    cleaned = secret_b32.strip().replace(" ", "").upper()
    pad = (-len(cleaned)) % 8
    key = base64.b32decode(cleaned + ("=" * pad), casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // interval)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code_int:06d}"


class GrowwAdapter(BrokerAdapter):
    name = "groww"

    def _headers(self) -> dict[str, str]:
        token = get_secret(self.cfg, "groww", "access_token")
        if not token:
            raise RuntimeError("Groww GROWW_ACCESS_TOKEN is missing.")
        return {
            "Authorization": f"Bearer {token}",
            "X-API-VERSION": "1.0",
            "Accept": "application/json",
        }

    def auth_status(self) -> dict[str, Any]:
        api_key = get_secret(self.cfg, "groww", "api_key")
        tok = get_secret(self.cfg, "groww", "access_token")
        return {
            "broker": self.name,
            "configured": bool(api_key or tok),
            "token_present": bool(tok),
            "note": "Groww Trading API (₹499+GST/mo) includes live quotes, ~3m intraday history, and orders (requires static IP for orders).",
        }

    def _groww_segment(self, exchange: str) -> tuple[str, str]:
        ex = exchange.upper()
        if ex in ("NFO", "BFO"):
            return ("NSE" if ex == "NFO" else "BSE"), "FNO"
        return ex, "CASH"

    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict[str, Any]:
        ex, seg = self._groww_segment(exchange)
        qs = urllib.parse.urlencode({
            "exchange": ex,
            "segment": seg,
            "trading_symbol": symbol.upper(),
        })
        res = http_json(f"{GROWW_API}/live-data/quote?{qs}", headers=self._headers())
        payload = res.get("payload", res.get("data", res)) if isinstance(res, dict) else {}
        ohlc = payload.get("ohlc") or {}
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "ltp": payload.get("last_price") or payload.get("ltp"),
            "open": ohlc.get("open"),
            "high": ohlc.get("high"),
            "low": ohlc.get("low"),
            "close": ohlc.get("close"),
            "volume": payload.get("volume"),
            "upper_circuit": payload.get("upper_circuit_limit"),
            "lower_circuit": payload.get("lower_circuit_limit"),
            "oi": payload.get("open_interest"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
    ) -> list[dict[str, Any]]:
        ex, seg = self._groww_segment(exchange)
        end_dt = now_ist()
        start_dt = end_dt - timedelta(days=days)
        qs = urllib.parse.urlencode({
            "exchange": ex,
            "segment": seg,
            "trading_symbol": symbol.upper(),
            "start_time": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "interval_in_minutes": INTERVAL_MINUTES.get(interval, "5"),
        })
        res = http_json(f"{GROWW_API}/historical/candle/range?{qs}", headers=self._headers())
        raw = (res.get("payload") or res.get("data") or {}).get("candles") or []
        candles: list[dict[str, Any]] = []
        for row in raw:
            ts, o, h, low_px, cl, vol = row[:6]
            if isinstance(ts, (int, float)):
                epoch = ts / 1000.0 if ts > 1e12 else ts
                ts_str = datetime.fromtimestamp(epoch, tz=IST).isoformat()
            else:
                ts_str = str(ts)
            candles.append({
                "timestamp": ts_str,
                "open": float(o),
                "high": float(h),
                "low": float(low_px),
                "close": float(cl),
                "volume": int(vol),
            })
        return candles

    def place_order(self, order: OrderRequest, confirm_token: str | None = None) -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        ex, seg = self._groww_segment(order.exchange)
        payload: dict[str, Any] = {
            "trading_symbol": order.symbol.upper(),
            "quantity": order.qty,
            "validity": "DAY",
            "exchange": ex,
            "segment": seg,
            "product": order.product.upper(),
            "order_type": order.order_type.upper(),
            "transaction_type": order.side.upper(),
            "order_reference_id": f"in-{uuid.uuid4().hex[:12]}",
        }
        if order.order_type.upper() in ("LIMIT", "SL") and order.price > 0:
            payload["price"] = order.price
        if order.order_type.upper() in ("SL", "SL-M") and order.trigger_price > 0:
            payload["trigger_price"] = order.trigger_price
        return http_json(f"{GROWW_API}/order/create", method="POST", headers=self._headers(), payload=payload)

    def exchange_totp_token(self, totp_code: str = "") -> dict[str, Any]:
        """Exchange Groww TOTP token (GROWW_API_KEY) + 6-digit TOTP for a daily access_token."""
        totp_token = get_secret(self.cfg, "groww", "api_key")
        if not totp_token:
            raise RuntimeError("Groww TOTP token missing (set GROWW_API_KEY).")
        code = totp_code.strip()
        if not code:
            totp_secret = get_secret(self.cfg, "groww", "totp_secret")
            if not totp_secret:
                raise RuntimeError("Pass --totp <6-digit-code> or set GROWW_TOTP_SECRET.")
            code = generate_totp(totp_secret)
        return http_json(
            f"{GROWW_API}/token/api/access",
            method="POST",
            headers={"Authorization": f"Bearer {totp_token}", "Content-Type": "application/json"},
            payload={"key_type": "totp", "totp": code},
        )
