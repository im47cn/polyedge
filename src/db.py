"""Async SQLite database layer with WAL mode."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import aiosqlite

from src.models import Market

_SCHEMA = """
CREATE TABLE IF NOT EXISTS markets (
    condition_id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    yes_token_id TEXT NOT NULL,
    no_token_id TEXT NOT NULL,
    tick_size REAL NOT NULL,
    neg_risk INTEGER NOT NULL DEFAULT 0,
    end_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    side TEXT NOT NULL,
    direction TEXT NOT NULL,
    price REAL NOT NULL,
    size REAL NOT NULL,
    order_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    strategy TEXT NOT NULL,
    linked_order_id TEXT,
    fill_price REAL,
    fill_size REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY,
    order_id TEXT,
    market_id TEXT NOT NULL,
    side TEXT NOT NULL,
    price REAL NOT NULL,
    size REAL NOT NULL,
    fee REAL NOT NULL DEFAULT 0,
    realized_pnl REAL NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id TEXT NOT NULL,
    side TEXT NOT NULL,
    size REAL NOT NULL DEFAULT 0,
    avg_entry REAL NOT NULL DEFAULT 0,
    current_price REAL NOT NULL DEFAULT 0,
    unrealized_pnl REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(market_id, side)
);

CREATE TABLE IF NOT EXISTS benchmark_trades (
    trade_id TEXT PRIMARY KEY,
    market TEXT NOT NULL,
    side TEXT NOT NULL,
    direction TEXT NOT NULL,
    price REAL NOT NULL,
    size REAL NOT NULL,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    period TEXT NOT NULL,
    my_pnl REAL NOT NULL DEFAULT 0,
    my_volume REAL NOT NULL DEFAULT 0,
    my_trades INTEGER NOT NULL DEFAULT 0,
    my_win_rate REAL NOT NULL DEFAULT 0,
    oat_pnl REAL NOT NULL DEFAULT 0,
    oat_volume REAL NOT NULL DEFAULT 0,
    oat_trades INTEGER NOT NULL DEFAULT 0,
    oat_win_rate REAL NOT NULL DEFAULT 0,
    alpha REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pending_arb_legs (
    arb_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    filled_side TEXT NOT NULL,
    filled_size REAL NOT NULL,
    filled_price REAL NOT NULL,
    pending_side TEXT NOT NULL,
    pending_token_id TEXT NOT NULL,
    pending_price REAL NOT NULL,
    pending_size REAL NOT NULL,
    neg_risk INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: str = "bot.db"):
        self._path = path
        self._db: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        self._db = await aiosqlite.connect(self._path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(_SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    async def get_table_names(self) -> list[str]:
        cursor = await self._db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        rows = await cursor.fetchall()
        return [r[0] for r in rows]

    # --- Markets ---

    async def upsert_market(self, market: Market) -> None:
        await self._db.execute(
            """INSERT INTO markets (condition_id, question, yes_token_id, no_token_id,
               tick_size, neg_risk, end_time)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(condition_id) DO UPDATE SET
               question=excluded.question, yes_token_id=excluded.yes_token_id,
               no_token_id=excluded.no_token_id, tick_size=excluded.tick_size,
               neg_risk=excluded.neg_risk, end_time=excluded.end_time""",
            (market.condition_id, market.question, market.yes_token_id,
             market.no_token_id, market.tick_size, int(market.neg_risk),
             market.end_time.isoformat()),
        )
        await self._db.commit()

    async def get_market(self, condition_id: str) -> Market | None:
        cursor = await self._db.execute(
            "SELECT * FROM markets WHERE condition_id = ?", (condition_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return Market(
            condition_id=row["condition_id"],
            question=row["question"],
            yes_token_id=row["yes_token_id"],
            no_token_id=row["no_token_id"],
            tick_size=row["tick_size"],
            neg_risk=bool(row["neg_risk"]),
            end_time=datetime.fromisoformat(row["end_time"]),
        )

    # --- Orders ---

    async def insert_order(self, *, order_id: str, market_id: str, side: str,
                           direction: str, price: float, size: float,
                           order_type: str, strategy: str,
                           linked_order_id: str | None = None) -> str:
        now = datetime.now(timezone.utc).isoformat()
        await self._db.execute(
            """INSERT INTO orders (order_id, market_id, side, direction, price, size,
               order_type, strategy, linked_order_id, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (order_id, market_id, side, direction, price, size,
             order_type, strategy, linked_order_id, now, now),
        )
        await self._db.commit()
        return order_id

    async def get_order(self, order_id: str) -> dict[str, Any] | None:
        cursor = await self._db.execute(
            "SELECT * FROM orders WHERE order_id = ?", (order_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def update_order_status(self, order_id: str, status: str,
                                  fill_price: float | None = None,
                                  fill_size: float | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self._db.execute(
            """UPDATE orders SET status=?, fill_price=?, fill_size=?, updated_at=?
               WHERE order_id=?""",
            (status, fill_price, fill_size, now, order_id),
        )
        await self._db.commit()

    # --- Trades ---

    async def insert_trade(self, *, trade_id: str, order_id: str | None,
                           market_id: str, side: str, price: float,
                           size: float, fee: float, realized_pnl: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self._db.execute(
            """INSERT OR IGNORE INTO trades
               (trade_id, order_id, market_id, side, price, size, fee, realized_pnl, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (trade_id, order_id, market_id, side, price, size, fee, realized_pnl, now),
        )
        await self._db.commit()

    async def get_trades(self, market_id: str | None = None,
                         limit: int = 100) -> list[dict]:
        if market_id:
            cursor = await self._db.execute(
                "SELECT * FROM trades WHERE market_id=? ORDER BY timestamp DESC LIMIT ?",
                (market_id, limit),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?", (limit,)
            )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # --- Positions ---

    async def upsert_position(self, market_id: str, side: str, size: float,
                              avg_entry: float, current_price: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        unrealized = (current_price - avg_entry) * size if side == "YES" else (avg_entry - current_price) * size
        await self._db.execute(
            """INSERT INTO positions (market_id, side, size, avg_entry, current_price, unrealized_pnl, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(market_id, side) DO UPDATE SET
               size=excluded.size, avg_entry=excluded.avg_entry,
               current_price=excluded.current_price, unrealized_pnl=excluded.unrealized_pnl,
               updated_at=excluded.updated_at""",
            (market_id, side, size, avg_entry, current_price, unrealized, now),
        )
        await self._db.commit()

    async def get_positions(self, market_id: str | None = None) -> list[dict]:
        if market_id:
            cursor = await self._db.execute(
                "SELECT * FROM positions WHERE market_id=? AND size > 0", (market_id,)
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM positions WHERE size > 0"
            )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # --- Benchmark Trades ---

    async def insert_benchmark_trade(self, *, trade_id: str, market: str,
                                     side: str, direction: str,
                                     price: float, size: float) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        try:
            await self._db.execute(
                """INSERT INTO benchmark_trades (trade_id, market, side, direction, price, size, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (trade_id, market, side, direction, price, size, now),
            )
            await self._db.commit()
            return True
        except Exception:
            return False  # Duplicate

    async def get_benchmark_trades(self, limit: int = 100) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT * FROM benchmark_trades ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # --- Snapshots ---

    async def insert_snapshot(self, *, period: str,
                              my_pnl: float, my_volume: float,
                              my_trades: int, my_win_rate: float,
                              oat_pnl: float, oat_volume: float,
                              oat_trades: int, oat_win_rate: float,
                              alpha: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self._db.execute(
            """INSERT INTO snapshots (timestamp, period, my_pnl, my_volume, my_trades,
               my_win_rate, oat_pnl, oat_volume, oat_trades, oat_win_rate, alpha)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (now, period, my_pnl, my_volume, my_trades, my_win_rate,
             oat_pnl, oat_volume, oat_trades, oat_win_rate, alpha),
        )
        await self._db.commit()

    async def get_snapshots(self, period: str, limit: int = 24) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT * FROM snapshots WHERE period=? ORDER BY timestamp DESC LIMIT ?",
            (period, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # --- Pending Arbitrage Legs (crash recovery) ---

    async def insert_pending_arb_leg(self, *, arb_id: str, market_id: str,
                                     filled_side: str, filled_size: float,
                                     filled_price: float, pending_side: str,
                                     pending_token_id: str, pending_price: float,
                                     pending_size: float, neg_risk: bool) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self._db.execute(
            """INSERT INTO pending_arb_legs
               (arb_id, market_id, filled_side, filled_size, filled_price,
                pending_side, pending_token_id, pending_price, pending_size,
                neg_risk, status, retry_count, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?)""",
            (arb_id, market_id, filled_side, filled_size, filled_price,
             pending_side, pending_token_id, pending_price, pending_size,
             int(neg_risk), now, now),
        )
        await self._db.commit()

    async def get_pending_arb_legs(self) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT * FROM pending_arb_legs WHERE status = 'pending'"
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def update_pending_arb_leg(self, arb_id: str, status: str,
                                     retry_count: int | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        if retry_count is not None:
            await self._db.execute(
                "UPDATE pending_arb_legs SET status=?, retry_count=?, updated_at=? WHERE arb_id=?",
                (status, retry_count, now, arb_id),
            )
        else:
            await self._db.execute(
                "UPDATE pending_arb_legs SET status=?, updated_at=? WHERE arb_id=?",
                (status, now, arb_id),
            )
        await self._db.commit()

    async def delete_pending_arb_leg(self, arb_id: str) -> None:
        await self._db.execute(
            "DELETE FROM pending_arb_legs WHERE arb_id=?", (arb_id,)
        )
        await self._db.commit()

    # --- Aggregates for dashboard ---

    async def get_daily_pnl(self) -> float:
        today = datetime.now(timezone.utc).date().isoformat()
        cursor = await self._db.execute(
            "SELECT COALESCE(SUM(realized_pnl), 0) FROM trades WHERE timestamp >= ?",
            (today,),
        )
        row = await cursor.fetchone()
        return float(row[0])

    async def get_total_pnl(self) -> float:
        cursor = await self._db.execute(
            "SELECT COALESCE(SUM(realized_pnl), 0) FROM trades"
        )
        row = await cursor.fetchone()
        return float(row[0])
