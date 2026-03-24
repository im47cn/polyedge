# src/watchdog.py
"""Monitors component health and triggers alerts/restarts."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 5  # seconds


@dataclass
class ComponentHealth:
    name: str
    max_silence: float
    critical: bool = False
    last_healthy: float = 0.0


class Watchdog:
    def __init__(self, notifier=None, executor=None):
        self._notifier = notifier
        self._executor = executor
        self._components: dict[str, ComponentHealth] = {}
        self._running = False

    def register(self, name: str, max_silence: float,
                 critical: bool = False) -> None:
        self._components[name] = ComponentHealth(
            name=name, max_silence=max_silence,
            critical=critical, last_healthy=time.time(),
        )

    def report_health(self, name: str, timestamp: float | None = None) -> None:
        if name in self._components:
            self._components[name].last_healthy = timestamp or time.time()

    async def run(self) -> None:
        self._running = True
        logger.info("Watchdog started")
        while self._running:
            await self.check_once()
            await asyncio.sleep(CHECK_INTERVAL)

    def stop(self) -> None:
        self._running = False

    async def check_once(self) -> None:
        now = time.time()
        for comp in self._components.values():
            silence = now - comp.last_healthy
            if silence > comp.max_silence:
                await self._handle_unhealthy(comp, silence)

    async def _handle_unhealthy(self, comp: ComponentHealth,
                                silence: float) -> None:
        if comp.critical:
            logger.error("%s unhealthy for %.1fs (CRITICAL)", comp.name, silence)
            if self._executor:
                self._executor.pause()
            if self._notifier:
                await self._notifier.critical(
                    f"{comp.name} unresponsive for {silence:.0f}s, trading paused"
                )
        else:
            logger.warning("%s unhealthy for %.1fs", comp.name, silence)
            if self._notifier:
                await self._notifier.important(
                    f"{comp.name} unresponsive for {silence:.0f}s"
                )
