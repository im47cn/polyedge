# src/notifications/telegram.py
"""Telegram notification system with event-level filtering and quiet hours."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)

_TELEGRAM_API = "https://api.telegram.org"


def _current_hour() -> int:
    return datetime.now(timezone.utc).hour


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str,
                 quiet_hours: tuple[int, int] | None = None):
        self._token = bot_token
        self._chat_id = chat_id
        self._quiet_start = quiet_hours[0] if quiet_hours else None
        self._quiet_end = quiet_hours[1] if quiet_hours else None
        self._enabled = bool(bot_token and chat_id)

    def _is_quiet(self) -> bool:
        if self._quiet_start is None:
            return False
        hour = _current_hour()
        if self._quiet_start > self._quiet_end:
            return hour >= self._quiet_start or hour < self._quiet_end
        return self._quiet_start <= hour < self._quiet_end

    async def critical(self, message: str) -> None:
        """Always sends, even during quiet hours."""
        await self._send(f"\U0001f534 CRITICAL\n{message}")

    async def important(self, message: str) -> None:
        """Always sends, even during quiet hours."""
        await self._send(f"\U0001f7e1 {message}")

    async def routine(self, message: str) -> None:
        """Suppressed during quiet hours."""
        if self._is_quiet():
            return
        await self._send(f"\U0001f7e2 {message}")

    async def _send(self, text: str) -> None:
        if not self._enabled:
            logger.debug("Telegram disabled, skipping: %s", text[:50])
            return
        try:
            url = f"{_TELEGRAM_API}/bot{self._token}/sendMessage"
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(url, json={
                    "chat_id": self._chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                })
                if resp.status_code != 200:
                    logger.error("Telegram send failed: %s", resp.text)
        except Exception:
            logger.exception("Telegram send error")
