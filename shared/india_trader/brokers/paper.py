"""SQLite-backed paper-trading ledger with Indian statutory charges & net P&L."""

from __future__ import annotations

import contextlib
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..config import expand_path
from ..costs import Segment, estimate_round_trip_charges
from ..ist_clock import now_ist
from .base import OrderRequest


class PaperLedger:
    """Persistent local paper broker for Cash Equity (MIS/CNC) & F&O (FUT/OPT)."""

    def __init__(self, db_path: str | Path, initial_capital_inr: float = 100000.0) -> None:
        self.db_path = expand_path(str(db_path))
        self.initial_capital_inr = float(initial_capital_inr)
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    starting_cash REAL NOT NULL,
                    cash_balance REAL NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS positions (
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    product TEXT NOT NULL,
                    segment TEXT NOT NULL,
                    net_qty INTEGER NOT NULL,
                    avg_price REAL NOT NULL,
                    PRIMARY KEY (symbol, exchange, product)
                );
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    side TEXT NOT NULL,
                    qty INTEGER NOT NULL,
                    fill_price REAL NOT NULL,
                    order_type TEXT NOT NULL,
                    product TEXT NOT NULL,
                    segment TEXT NOT NULL,
                    realized_gross_pnl REAL NOT NULL,
                    charges REAL NOT NULL,
                    realized_net_pnl REAL NOT NULL,
                    status TEXT NOT NULL,
                    tag TEXT
                );
                """
            )
            cur = conn.execute("SELECT COUNT(*) FROM account")
            if cur.fetchone()[0] == 0:
                conn.execute(
                    "INSERT INTO account (id, starting_cash, cash_balance, updated_at) VALUES (1, ?, ?, ?)",
                    (self.initial_capital_inr, self.initial_capital_inr, now_ist().isoformat()),
                )

    def get_summary(self) -> dict[str, Any]:
        with self._connect() as conn:
            acct = dict(conn.execute("SELECT * FROM account WHERE id = 1").fetchone())
            positions = [dict(r) for r in conn.execute("SELECT * FROM positions WHERE net_qty != 0").fetchall()]
            today = now_ist().date().isoformat()
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(realized_gross_pnl), 0) AS gross_pnl,
                    COALESCE(SUM(charges), 0) AS total_charges,
                    COALESCE(SUM(realized_net_pnl), 0) AS net_pnl,
                    COUNT(*) AS orders_today
                FROM orders WHERE timestamp LIKE ?
                """,
                (f"{today}%",),
            ).fetchone()
        return {
            "paper": True,
            "ledger_path": str(self.db_path),
            "starting_cash_inr": round(acct["starting_cash"], 2),
            "cash_balance_inr": round(acct["cash_balance"], 2),
            "open_positions": positions,
            "today": dict(row),
        }

    def execute_order(self, order: OrderRequest, fill_price: float) -> dict[str, Any]:
        """Record a simulated paper fill and update position + net-of-charges cash."""
        if fill_price <= 0:
            raise ValueError("fill_price must be positive")
        if order.qty <= 0:
            raise ValueError("qty must be positive")

        side = order.side.upper()
        if side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")

        signed_qty = order.qty if side == "BUY" else -order.qty
        ts = now_ist().isoformat()
        order_id = f"PAPER-{uuid.uuid4().hex[:10].upper()}"
        realized_gross = 0.0
        charges = 0.0
        realized_net = 0.0
        segment: Segment = order.segment  # type: ignore[assignment]

        with self._connect() as conn:
            pos = conn.execute(
                "SELECT net_qty, avg_price FROM positions WHERE symbol = ? AND exchange = ? AND product = ?",
                (order.symbol.upper(), order.exchange.upper(), order.product.upper()),
            ).fetchone()
            cur_qty = int(pos["net_qty"]) if pos else 0
            cur_avg = float(pos["avg_price"]) if pos else 0.0

            if cur_qty == 0 or (cur_qty > 0 and signed_qty > 0) or (cur_qty < 0 and signed_qty < 0):
                new_qty = cur_qty + signed_qty
                new_avg = ((abs(cur_qty) * cur_avg) + (abs(signed_qty) * fill_price)) / abs(new_qty)
            else:
                closed_qty = min(abs(cur_qty), abs(signed_qty))
                buy_px = cur_avg if cur_qty > 0 else fill_price
                sell_px = fill_price if cur_qty > 0 else cur_avg
                breakdown = estimate_round_trip_charges(segment, closed_qty, buy_px, sell_px)
                realized_gross = breakdown.gross_pnl
                charges = breakdown.total_charges
                realized_net = breakdown.net_pnl
                new_qty = cur_qty + signed_qty
                if new_qty == 0:
                    new_avg = 0.0
                elif (cur_qty > 0 and new_qty > 0) or (cur_qty < 0 and new_qty < 0):
                    new_avg = cur_avg
                else:
                    new_avg = fill_price

            if pos:
                conn.execute(
                    "UPDATE positions SET net_qty = ?, avg_price = ?, segment = ? WHERE symbol = ? AND exchange = ? AND product = ?",
                    (new_qty, round(new_avg, 4), segment, order.symbol.upper(), order.exchange.upper(), order.product.upper()),
                )
            else:
                conn.execute(
                    "INSERT INTO positions (symbol, exchange, product, segment, net_qty, avg_price) VALUES (?, ?, ?, ?, ?, ?)",
                    (order.symbol.upper(), order.exchange.upper(), order.product.upper(), segment, new_qty, round(new_avg, 4)),
                )

            conn.execute(
                "UPDATE account SET cash_balance = cash_balance + ?, updated_at = ? WHERE id = 1",
                (realized_net, ts),
            )
            conn.execute(
                """
                INSERT INTO orders (
                    order_id, timestamp, symbol, exchange, side, qty, fill_price,
                    order_type, product, segment, realized_gross_pnl, charges,
                    realized_net_pnl, status, tag
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'COMPLETE', ?)
                """,
                (
                    order_id, ts, order.symbol.upper(), order.exchange.upper(), side,
                    order.qty, round(fill_price, 4), order.order_type.upper(),
                    order.product.upper(), segment, realized_gross, charges,
                    realized_net, order.tag,
                ),
            )

        return {
            "paper": True,
            "order_id": order_id,
            "timestamp": ts,
            "symbol": order.symbol.upper(),
            "exchange": order.exchange.upper(),
            "side": side,
            "qty": order.qty,
            "fill_price": round(fill_price, 4),
            "product": order.product.upper(),
            "segment": segment,
            "realized_gross_pnl": realized_gross,
            "charges": charges,
            "realized_net_pnl": realized_net,
            "status": "COMPLETE",
        }
