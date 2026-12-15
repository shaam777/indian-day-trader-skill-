"""Fyers API v3 adapter (free API & historical intraday data since ~2017)."""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import IST, now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

FYERS_API = "https://api-t1.fyers.in/api/v3"
FYERS_DATA = "https://api-t1.fyers.in/data"

INTERVAL_MAP = {
    "1m": "1",
    "2m": "2",
    "3m": "3",
    "5m": "5",
    "10m": "10",
    "15m": "15",
    "30m": "30",
    "60m": "60",
    "1h": "60",
    "1d": "D",
}


def to_fyers_symbol(symbol: str, exchange: str = "NSE") -> str:
    sym = symbol.strip().upper()
    if ":" in sym:
        return sym
    if sym in ("NIFTY", "NIFTY 50", "NIFTY50"):
        return "NSE:NIFTY50-INDEX"
    if sym in ("BANKNIFTY", "NIFTY BANK"):
        return "NSE:NIFTYBANK-INDEX"
    if sym == "FINNIFTY":
        return "NSE:FINNIFTY-INDEX"
    ex = exchange.upper()
    if ex in ("NFO", "BFO"):
        return f"{'NSE' if ex == 'NFO' else 'BSE'}:{sym}"
    return f"{ex}:{sym}-EQ"


class FyersAdapter(BrokerAdapter):
    name = "fyers"

    def _client_id(self) -> str:
        return get_secret(self.cfg, "fyers", "client_id")

    def _token(self) -> str:
        return get_secret(self.cfg, "fyers", "access_token")

    def _headers(self) -> dict[str, str]:
        token = self._token()
        cid = self._client_id()
        if not token or not cid:
            raise RuntimeError("Fyers credentials missing (set client_id and FYERS_ACCESS_TOKEN).")
        return {"Authorization": f"{cid}:{token}"}

    def auth_status(self) -> dict[str, Any]:
        cid = self._client_id()
        tok = self._token()
        redirect = self.cfg.get("brokers", {}).get("fyers", {}).get("redirect_uri", "http://127.0.0.1:8080/callback")
        login_url = (
            f"{FYERS_API}/generate-authcode?client_id={urllib.parse.quote(cid)}"
            f"&redirect_uri={urllib.parse.quote(redirect)}&response_type=code&state=india_trader"
            if cid
            else ""
        )
        return {
            "broker": self.name,
            "configured": bool(cid),
            "token_present": bool(tok),
            "daily_login_url": login_url,
        }

    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict[str, Any]:
        fsym = to_fyers_symbol(symbol, exchange)
        url = f"{FYERS_DATA}/quotes?symbols={urllib.parse.quote(fsym)}"
        res = http_json(url, headers=self._headers())
        row = (res.get("d") or [{}])[0].get("v", {})
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "broker_symbol": fsym,
            "ltp": row.get("lp"),
            "open": row.get("open_price"),
            "high": row.get("high_price"),
            "low": row.get("low_price"),
            "prev_close": row.get("prev_close_price"),
            "volume": row.get("volume"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
    ) -> list[dict[str, Any]]:
        fsym = to_fyers_symbol(symbol, exchange)
        res_code = INTERVAL_MAP.get(interval, "5")
        end_dt = now_ist().date()
        start_dt = end_dt - timedelta(days=days)
        qs = urllib.parse.urlencode({
            "symbol": fsym,
            "resolution": res_code,
            "date_format": "1",
            "range_from": start_dt.isoformat(),
            "range_to": end_dt.isoformat(),
            "cont_flag": "1",
        })
        data = http_json(f"{FYERS_DATA}/history?{qs}", headers=self._headers())
        candles: list[dict[str, Any]] = []
        for c in data.get("candles", []) or []:
            ts, o, h, low_px, cl, vol = c[:6]
            candles.append({
                "timestamp": datetime.fromtimestamp(ts, tz=IST).isoformat(),
                "open": float(o),
                "high": float(h),
                "low": float(low_px),
                "close": float(cl),
                "volume": int(vol),
            })
        return candles

    def place_order(self, order: OrderRequest, confirm_token: str | None = None) -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        order_type_map = {"LIMIT": 1, "MARKET": 2, "SL-M": 3, "SL": 4}
        product_map = {"CNC": "CNC", "MIS": "INTRADAY", "NRML": "MARGIN"}
        payload = {
            "symbol": to_fyers_symbol(order.symbol, order.exchange),
            "qty": order.qty,
            "type": order_type_map.get(order.order_type.upper(), 2),
            "side": 1 if order.side.upper() == "BUY" else -1,
            "productType": product_map.get(order.product.upper(), "INTRADAY"),
            "limitPrice": order.price if order.order_type.upper() in ("LIMIT", "SL") else 0,
            "stopPrice": order.trigger_price if order.order_type.upper() in ("SL", "SL-M") else 0,
            "validity": "DAY",
            "disclosedQty": 0,
            "offlineOrder": False,
        }
        return http_json(f"{FYERS_API}/orders/sync", method="POST", headers=self._headers(), payload=payload)
