# src/benchmark/tracker.py
"""Polls Uncommon-Oat's trades from Polymarket Data API."""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

import httpx

from src.config import AppConfig
from src.db import Database

logger = logging.getLogger(__name__)


class BenchmarkTracker:
    def __init__(self, config: AppConfig, db: Database,
                 on_new_trade: Callable[[dict], None] | None = None):
        self._data_url = config.polymarket.data_url
        self._target = config.benchmark.target_address
        self._interval = config.benchmark.poll_interval
        self._db = db
        self._on_new_trade = on_new_trade
        self._seen_ids: set[str] = set()
        self._running = False
        self._last_poll: float = 0
        self._backoff: float = 2.0

    async def run(self) -> None:
        self._running = True
        async with httpx.AsyncClient(timeout=15.0) as client:
            logger.info("Benchmark tracker started (target=%s)", self._target[:10])
            while self._running:
                try:
                    await self._poll(client)
                    self._last_poll = asyncio.get_event_loop().time()
                    self._backoff = 2.0  # Reset on success
                except httpx.HTTPStatusError as e:
                    if e.response.status_code == 429:
                        logger.warning("Rate limited, backing off %.1fs", self._backoff)
                        await asyncio.sleep(self._backoff)
                        self._backoff = min(self._backoff * 2, 30.0)
                        continue
                    else:
                        logger.exception("Benchmark poll error")
                except Exception:
                    logger.exception("Benchmark poll error")
                await asyncio.sleep(self._interval)

    def stop(self) -> None:
        self._running = False

    async def _poll(self, client: httpx.AsyncClient) -> None:
        url = f"{self._data_url}/activity"
        params = {"user": self._target, "limit": "50"}
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        trades = resp.json()

        for trade in trades:
            tid = trade.get("id", trade.get("trade_id", ""))
            if not tid or tid in self._seen_ids:
                continue
            self._seen_ids.add(tid)

            await self._db.insert_benchmark_trade(
                trade_id=tid,
                market=trade.get("market", ""),
                side=trade.get("side", ""),
                direction=trade.get("direction", "BUY"),
                price=float(trade.get("price", 0)),
                size=float(trade.get("size", 0)),
            )

            if self._on_new_trade:
                self._on_new_trade(trade)
