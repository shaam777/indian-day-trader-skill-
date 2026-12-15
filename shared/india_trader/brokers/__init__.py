"""Broker factory and active data-source resolver."""

from __future__ import annotations

from typing import Any

from .angelone import AngelOneAdapter
from .base import BrokerAdapter
from .dhan import DhanAdapter
from .fyers import FyersAdapter
from .groww import GrowwAdapter
from .paper import PaperLedger
from .upstox import UpstoxAdapter
from .yahoo_fallback import YahooFallbackAdapter
from .zerodha import ZerodhaAdapter

ADAPTERS: dict[str, type[BrokerAdapter]] = {
    "fyers": FyersAdapter,
    "angelone": AngelOneAdapter,
    "upstox": UpstoxAdapter,
    "zerodha": ZerodhaAdapter,
    "groww": GrowwAdapter,
    "dhan": DhanAdapter,
    "yahoo_fallback": YahooFallbackAdapter,
}


def get_broker_adapter(
    cfg: dict[str, Any],
    broker_name: str | None = None,
    fallback_to_yahoo: bool = True,
) -> BrokerAdapter:
    """Instantiate configured Indian broker adapter, falling back to Yahoo if unauthenticated."""
    selected = (broker_name or cfg.get("broker") or "fyers").lower()
    cls = ADAPTERS.get(selected, YahooFallbackAdapter)
    adapter = cls(cfg)
    if fallback_to_yahoo and selected != "yahoo_fallback":
        status = adapter.auth_status()
        if not (status.get("configured") and status.get("token_present")):
            return YahooFallbackAdapter(cfg)
    return adapter


__all__ = [
    "ADAPTERS",
    "AngelOneAdapter",
    "BrokerAdapter",
    "DhanAdapter",
    "FyersAdapter",
    "GrowwAdapter",
    "PaperLedger",
    "UpstoxAdapter",
    "YahooFallbackAdapter",
    "ZerodhaAdapter",
    "get_broker_adapter",
]
