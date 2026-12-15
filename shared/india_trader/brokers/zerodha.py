"""Zerodha Kite Connect v3 adapter."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

KITE_API = "https://api.kite.trade"

INTERVAL_MAP = {
    "1m": "minute",
    "3m": "3minute",
    "5m": "5minute",
    "10m": "10minute",
    "15m": "15minute",
    "30m": "30minute",
    "60m": "60minute",
    "1h": "60minute",
    "1d": "day",
}


class ZerodhaAdapter(BrokerAdapter):
    name = "zerodha"

    def _headers(self) -> dict[str, str]:
        api_key = get_secret(self.cfg, "zerodha", "api_key")
        tok = get_secret(self.cfg, "zerodha", "access_token")
        if not api_key or not tok:
            raise RuntimeError("Zerodha KITE_API_KEY and KITE_ACCESS_TOKEN are required.")
        return {"X-Kite-Version": "3", "Authorization": f"token {api_key}:{tok}"}

    def auth_status(self) -> dict[str, Any]:
        key = get_secret(self.cfg, "zerodha", "api_key")
        tok = get_secret(self.cfg, "zerodha", "access_token")
        login_url = f"https://kite.zerodha.com/connect/login?v=3&api_key={urllib.parse.quote(key)}" if key else ""
        return {
            "broker": self.name,
            "configured": bool(key),
            "token_present": bool(tok),
            "daily_login_url": login_url,
            "note": "Kite Connect historical/live feeds require the ₹500/month Connect plan.",
        }

    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict[str, Any]:
        inst = f"{exchange.upper()}:{symbol.upper()}"
        res = http_json(f"{KITE_API}/quote?i={urllib.parse.quote(inst)}", headers=self._headers())
        row = (res.get("data") or {}).get(inst, {})
        ohlc = row.get("ohlc") or {}
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "ltp": row.get("last_price"),
            "open": ohlc.get("open"),
            "high": ohlc.get("high"),
            "low": ohlc.get("low"),
            "close": ohlc.get("close"),
            "volume": row.get("volume"),
            "upper_circuit": row.get("upper_circuit_limit"),
            "lower_circuit": row.get("lower_circuit_limit"),
            "oi": row.get("oi"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
        instrument_token: str = "",
    ) -> list[dict[str, Any]]:
        if not instrument_token:
            raise ValueError("Zerodha historical API requires numeric instrument_token.")
        end_dt = now_ist()
        start_dt = end_dt - timedelta(days=days)
        k_int = INTERVAL_MAP.get(interval, "5minute")
        qs = urllib.parse.urlencode({
            "from": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "to": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        })
        res = http_json(f"{KITE_API}/instruments/historical/{instrument_token}/{k_int}?{qs}", headers=self._headers())
        candles: list[dict[str, Any]] = []
        for row in (res.get("data") or {}).get("candles") or []:
            ts, o, h, low_px, cl, vol = row[:6]
            candles.append({
                "timestamp": str(ts),
                "open": float(o),
                "high": float(h),
                "low": float(low_px),
                "close": float(cl),
                "volume": int(vol),
            })
        return candles

    def build_order_params(self, order: OrderRequest) -> dict[str, Any]:
        """Build Kite Connect v3 regular order form parameters."""
        params: dict[str, Any] = {
            "exchange": order.exchange.upper(),
            "tradingsymbol": order.symbol.upper(),
            "transaction_type": order.side.upper(),
            "quantity": order.qty,
            "product": order.product.upper(),
            "order_type": order.order_type.upper(),
            "validity": "DAY",
            "tag": order.tag[:20],
        }
        if order.order_type.upper() in ("LIMIT", "SL") and order.price > 0:
            params["price"] = order.price
        if order.order_type.upper() in ("SL", "SL-M") and order.trigger_price > 0:
            params["trigger_price"] = order.trigger_price
        return params

    def place_order(self, order: OrderRequest, confirm_token: str | None = None) -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        encoded = urllib.parse.urlencode(self.build_order_params(order)).encode("utf-8")
        headers = self._headers()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(f"{KITE_API}/orders/regular", data=encoded, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code} from {KITE_API}/orders/regular: {body}") from exc
