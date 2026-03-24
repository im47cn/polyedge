# src/positions/manager.py
"""In-memory position tracking with SQLite persistence."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.db import Database

logger = logging.getLogger(__name__)


@dataclass
class LivePosition:
    market_id: str
    side: str
    size: float = 0.0
    avg_entry: float = 0.0
    total_cost: float = 0.0


class PositionManager:
    def __init__(self, db: Database):
        self._db = db
        self._positions: dict[str, LivePosition] = {}  # key: "market_id:side"

    def _key(self, market_id: str, side: str) -> str:
        return f"{market_id}:{side}"

    async def on_fill(self, market_id: str, side: str,
                      price: float, size: float) -> None:
        key = self._key(market_id, side)
        pos = self._positions.get(key)
        if pos is None:
            pos = LivePosition(market_id=market_id, side=side)
            self._positions[key] = pos

        # Weighted average entry
        new_cost = pos.total_cost + price * size
        new_size = pos.size + size
        pos.total_cost = new_cost
        pos.size = new_size
        pos.avg_entry = new_cost / new_size if new_size > 0 else 0

        # Persist
        await self._db.upsert_position(
            market_id, side, pos.size, pos.avg_entry, price
        )

    def get_position(self, market_id: str, side: str) -> LivePosition | None:
        return self._positions.get(self._key(market_id, side))

    def get_total_exposure(self) -> float:
        return sum(p.total_cost for p in self._positions.values())

    def get_market_exposure(self, market_id: str) -> float:
        return sum(
            p.total_cost for p in self._positions.values()
            if p.market_id == market_id
        )

    def clear_position(self, market_id: str, side: str) -> None:
        key = self._key(market_id, side)
        self._positions.pop(key, None)

    async def persist_all(self) -> None:
        for pos in self._positions.values():
            await self._db.upsert_position(
                pos.market_id, pos.side, pos.size,
                pos.avg_entry, pos.avg_entry,
            )
