# src/execution/heartbeat.py
"""Sends periodic heartbeats to keep open orders alive."""

from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL = 5  # seconds
DANGER_THRESHOLD = 8    # seconds since last success


class HeartbeatManager:
    def __init__(self, client, notifier=None, executor=None):
        self._client = client
        self._notifier = notifier
        self._executor = executor
        self._running = False
        self._last_success: float = time.time()

    @property
    def last_success(self) -> float:
        return self._last_success

    async def run(self) -> None:
        self._running = True
        logger.info("Heartbeat manager started (interval=%ds)", HEARTBEAT_INTERVAL)
        while self._running:
            try:
                await self._client.send_heartbeat()
                self._last_success = time.time()
            except Exception as e:
                elapsed = time.time() - self._last_success
                logger.error("Heartbeat failed (%.1fs since last): %s", elapsed, e)
                if elapsed > DANGER_THRESHOLD:
                    if self._executor:
                        self._executor.pause()
                    if self._notifier:
                        await self._notifier.critical(
                            f"Heartbeat failed for {elapsed:.0f}s, trading paused"
                        )
            await asyncio.sleep(HEARTBEAT_INTERVAL)

    def stop(self) -> None:
        self._running = False
