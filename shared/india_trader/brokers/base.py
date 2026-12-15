"""Unified broker interface, HTTP helper, and live-order safety guard."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class OrderRequest:
    symbol: str
    exchange: str          # NSE | BSE | NFO | BFO
    side: str              # BUY | SELL
    qty: int
    order_type: str        # MARKET | LIMIT | SL | SL-M
    product: str           # MIS | CNC | NRML
    price: float = 0.0
    trigger_price: float = 0.0
    segment: str = "EQ_MIS"  # EQ_MIS | EQ_CNC | FUT | OPT
    tag: str = "india-trader-skill"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LiveOrderBlockedError(PermissionError):
    """Raised when a live order is attempted without explicit human approval."""


def http_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 15,
) -> Any:
    """Perform a standard-library JSON HTTP request."""
    req_headers = {"Accept": "application/json", "User-Agent": "IndiaTraderSkill/0.1"}
    if headers:
        req_headers.update(headers)
    data_bytes: bytes | None = None
    if payload is not None:
        data_bytes = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc


def enforce_live_confirmation(
    cfg: dict[str, Any],
    confirm_token: str | None,
    *,
    require_tty: bool = False,
    interactive_confirmed: bool | None = None,
) -> None:
    """Enforce paper-by-default and explicit human TTY confirmation before live routing."""
    if cfg.get("paper", True):
        raise LiveOrderBlockedError(
            "Config has paper=true. Set paper=false in config.json and complete interactive confirmation for live orders."
        )
    if cfg.get("require_explicit_yes", True) and confirm_token != "YES":
        raise LiveOrderBlockedError(
            "Explicit human confirmation required: pass --confirm YES only after user approves."
        )
    if require_tty:
        is_tty = sys.stdin.isatty() if interactive_confirmed is None else interactive_confirmed
        if not is_tty:
            raise LiveOrderBlockedError(
                "Live orders require an interactive human terminal (TTY) challenge; automated non-interactive live routing is blocked."
            )
        if interactive_confirmed is False:
            raise LiveOrderBlockedError("Interactive live-order challenge did not match.")


class BrokerAdapter(ABC):
    """Abstract interface implemented by Indian broker connectors and paper ledger."""

    name: str = "base"

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg

    @abstractmethod
    def auth_status(self) -> dict[str, Any]:
        """Return credential & daily token readiness (never exposes raw secrets)."""

    @abstractmethod
    def get_quote(self, symbol: str, exchange: str = "NSE") -> dict[str, Any]:
        """Fetch latest quote dict with at least symbol, exchange, ltp."""

    @abstractmethod
    def get_historical_candles(
        self,
        symbol: str,
        interval: str = "5m",
        days: int = 5,
        exchange: str = "NSE",
    ) -> list[dict[str, Any]]:
        """Fetch normalized OHLCV candles in ascending chronological order."""

    @abstractmethod
    def place_order(self, order: OrderRequest, confirm_token: str | None = None) -> dict[str, Any]:
        """Submit order (paper ledger or live broker after explicit human gate)."""
