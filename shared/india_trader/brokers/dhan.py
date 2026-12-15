"""DhanHQ v2 adapter (free trading API; optional paid Data API for historical charts)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..config import get_secret
from ..ist_clock import now_ist
from .base import BrokerAdapter, OrderRequest, enforce_live_confirmation, http_json

DHAN_API = "https://api.dhan.co/v2"

INTERVAL_MAP = {"1m": "1", "5m": "5", "15m": "15", "25m": "25", "60m": "60", "1h": "60"}


class DhanAdapter(BrokerAdapter):
    name = "dhan"

    def _headers(self) -> dict[str, str]:
        cid = get_secret(self.cfg, "dhan", "client_id")
        tok = get_secret(self.cfg, "dhan", "access_token")
        if not cid or not tok:
            raise RuntimeError("Dhan DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN are required.")
        return {"client-id": cid, "access-token": tok}

    def auth_status(self) -> dict[str, Any]:
        cid = get_secret(self.cfg, "dhan", "client_id")
        tok = get_secret(self.cfg, "dhan", "access_token")
        return {
            "broker": self.name,
            "configured": bool(cid),
            "token_present": bool(tok),
            "note": "DhanHQ Trading API is free; intensive historical/data feeds require ₹499+GST/month Data API.",
        }

    def get_quote(self, symbol: str, exchange: str = "NSE", security_id: str = "") -> dict[str, Any]:
        if not security_id:
            raise ValueError("Dhan requires numeric security_id.")
        seg = "NSE_EQ" if exchange.upper() == "NSE" else ("BSE_EQ" if exchange.upper() == "BSE" else "NSE_FNO")
        res = http_json(f"{DHAN_API}/marketfeed/ltp", method="POST", headers=self._headers(), payload={seg: [int(security_id)]})
        row = ((res.get("data") or {}).get(seg) or {}).get(str(security_id), {})
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "ltp": row.get("last_price"),
            "source": self.name,
        }

    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
        security_id: str = "",
    ) -> list[dict[str, Any]]:
        if not security_id:
            raise ValueError("Dhan requires numeric security_id.")
        end_dt = now_ist()
        start_dt = end_dt - timedelta(days=days)
        seg = "NSE_EQ" if exchange.upper() == "NSE" else ("BSE_EQ" if exchange.upper() == "BSE" else "NSE_FNO")
        payload = {
            "securityId": str(security_id),
            "exchangeSegment": seg,
            "instrument": "EQUITY" if "EQ" in seg else "OPTIDX",
            "interval": INTERVAL_MAP.get(interval, "5"),
            "fromDate": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "toDate": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        }
        res = http_json(f"{DHAN_API}/charts/intraday", method="POST", headers=self._headers(), payload=payload)
        opens = res.get("open", []) or []
        highs = res.get("high", []) or []
        lows = res.get("low", []) or []
        closes = res.get("close", []) or []
        vols = res.get("volume", []) or []
        tss = res.get("timestamp", []) or []
        candles: list[dict[str, Any]] = []
        for idx, ts in enumerate(tss):
            candles.append({
                "timestamp": str(ts),
                "open": float(opens[idx]),
                "high": float(highs[idx]),
                "low": float(lows[idx]),
                "close": float(closes[idx]),
                "volume": int(vols[idx]),
            })
        return candles

    def place_order(self, order: OrderRequest, confirm_token: str | None = None, security_id: str = "") -> dict[str, Any]:
        enforce_live_confirmation(self.cfg, confirm_token)
        product_map = {"MIS": "INTRADAY", "CNC": "CNC", "NRML": "MARGIN"}
        seg = "NSE_EQ" if order.exchange.upper() == "NSE" else ("BSE_EQ" if order.exchange.upper() == "BSE" else "NSE_FNO")
        payload = {
            "dhanClientId": get_secret(self.cfg, "dhan", "client_id"),
            "transactionType": order.side.upper(),
            "exchangeSegment": seg,
            "productType": product_map.get(order.product.upper(), "INTRADAY"),
            "orderType": order.order_type.upper(),
            "validity": "DAY",
            "securityId": str(security_id),
            "quantity": order.qty,
            "price": order.price,
            "triggerPrice": order.trigger_price,
        }
        return http_json(f"{DHAN_API}/orders", method="POST", headers=self._headers(), payload=payload)
