"""Angel One SmartAPI adapter (free API & historical intraday candle endpoint)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

SMART_BASE = "https://apiconnect.angelone.in/rest"
SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"

INTERVAL_MAP = {
    "1m": "ONE_MINUTE",
    "3m": "THREE_MINUTE",
    "5m": "FIVE_MINUTE",
    "10m": "TEN_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "60m": "ONE_HOUR",
    "1h": "ONE_HOUR",
    "1d": "ONE_DAY",
}


class AngelOneAdapter(BrokerAdapter):
    name = "angelone"

    def _headers(self) -> dict[str, str]:
        api_key = get_secret(self.cfg, "angelone", "api_key")
        jwt = get_secret(self.cfg, "angelone", "jwt_token")
        if not api_key or not jwt:
            raise RuntimeError("Angel One credentials missing (ANGELONE_API_KEY and ANGELONE_JWT_TOKEN).")
        return {
            "X-PrivateKey": api_key,
            "Authorization": f"Bearer {jwt}",
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "127.0.0.1",
            "X-MACAddress": "00:00:00:00:00:00",
        }

    def auth_status(self) -> dict[str, Any]:
        api_key = get_secret(self.cfg, "angelone", "api_key")
        jwt = get_secret(self.cfg, "angelone", "jwt_token")
        return {
            "broker": self.name,
            "configured": bool(api_key),
            "token_present": bool(jwt),
            "scrip_master_url": SCRIP_MASTER_URL,
        }

    def get_quote(self, symbol: str, exchange: str = "NSE", symbol_token: str = "") -> dict[str, Any]:
        if not symbol_token:
            raise ValueError("Angel One requires symbol_token (from OpenAPIScripMaster.json).")
        payload = {"mode": "FULL", "exchangeTokens": {exchange.upper(): [symbol_token]}}
        res = http_json(f"{SMART_BASE}/secure/angelbroking/market/v1/quote/", method="POST", headers=self._headers(), payload=payload)
        fetched = ((res.get("data") or {}).get("fetched") or [{}])[0]
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "ltp": fetched.get("ltp"),
            "open": fetched.get("open"),
            "high": fetched.get("high"),
            "low": fetched.get("low"),
            "close": fetched.get("close"),
            "volume": fetched.get("tradeVolume"),
            "upper_circuit": fetched.get("upperCircuit"),
            "lower_circuit": fetched.get("lowerCircuit"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
        symbol_token: str = "",
    ) -> list[dict[str, Any]]:
        if not symbol_token:
            raise ValueError("Angel One requires symbol_token (from OpenAPIScripMaster.json).")
        end_dt = now_ist()
        start_dt = end_dt - timedelta(days=days)
        payload = {
            "exchange": exchange.upper(),
            "symboltoken": symbol_token,
            "interval": INTERVAL_MAP.get(interval, "FIVE_MINUTE"),
            "fromdate": start_dt.strftime("%Y-%m-%d %H:%M"),
            "todate": end_dt.strftime("%Y-%m-%d %H:%M"),
        }
        res = http_json(f"{SMART_BASE}/secure/angelbroking/historical/v1/getCandleData", method="POST", headers=self._headers(), payload=payload)
        candles: list[dict[str, Any]] = []
        for row in res.get("data", []) or []:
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

    def place_order(self, order: OrderRequest, confirm_token: str | None = None, symbol_token: str = "") -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        product_map = {"MIS": "INTRADAY", "CNC": "DELIVERY", "NRML": "CARRYFORWARD"}
        payload = {
            "variety": "NORMAL",
            "tradingsymbol": order.symbol.upper(),
            "symboltoken": symbol_token,
            "transactiontype": order.side.upper(),
            "exchange": order.exchange.upper(),
            "ordertype": order.order_type.upper(),
            "producttype": product_map.get(order.product.upper(), "INTRADAY"),
            "duration": "DAY",
            "price": str(order.price),
            "triggerprice": str(order.trigger_price),
            "quantity": str(order.qty),
        }
        return http_json(f"{SMART_BASE}/secure/angelbroking/order/v1/placeOrder", method="POST", headers=self._headers(), payload=payload)
