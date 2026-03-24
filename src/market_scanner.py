"""Polls Gamma API for active crypto short-term prediction markets."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Callable

import httpx

from src.config import AppConfig
from src.models import Market

logger = logging.getLogger(__name__)

SCAN_INTERVAL = 30  # seconds


def _parse_market(
    raw: dict,
    crypto_keywords: list[str] | None = None,
    timeframes: list[str] | None = None,
) -> Market | None:
    """Parse a raw Gamma API market dict into a Market, or None if filtered out."""
    if raw.get("closed", False):
        return None

    question = raw.get("question", "")

    # Filter by crypto keywords if provided
    if crypto_keywords:
        q_upper = question.upper()
        if not any(kw.upper() in q_upper for kw in crypto_keywords):
            return None

    # Filter by timeframe if provided
    if timeframes:
        q_lower = question.lower()
        if not any(tf.lower() in q_lower for tf in timeframes):
            return None

    # Parse token IDs
    token_ids_raw = raw.get("clobTokenIds", "[]")
    if isinstance(token_ids_raw, str):
        token_ids = json.loads(token_ids_raw)
    else:
        token_ids = token_ids_raw

    if len(token_ids) < 2:
        return None

    # Parse end date
    end_str = raw.get("endDate", "")
    try:
        end_time = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None

    # Skip already expired
    if end_time <= datetime.now(timezone.utc):
        return None

    tick_size_str = raw.get("minimumTickSize", "0.01")
    tick_size = float(tick_size_str) if tick_size_str else 0.01

    return Market(
        condition_id=raw["conditionId"],
        question=question,
        yes_token_id=token_ids[0],
        no_token_id=token_ids[1],
        tick_size=tick_size,
        neg_risk=bool(raw.get("negRisk", False)),
        end_time=end_time,
    )


class MarketScanner:
    def __init__(
        self,
        config: AppConfig,
        on_new_market: Callable[[Market], None] | None = None,
        on_market_settled: Callable[[str], None] | None = None,
    ):
        self._config = config
        self._gamma_url = config.polymarket.gamma_url
        self._keywords = config.strategy.markets
        self._timeframes = config.strategy.timeframes
        self._on_new_market = on_new_market
        self._on_market_settled = on_market_settled
        self.active_markets: dict[str, Market] = {}
        self._running = False
        self._client: httpx.AsyncClient | None = None
        self._last_scan: float = 0.0

    async def run(self) -> None:
        self._running = True
        self._client = httpx.AsyncClient(timeout=15.0)
        logger.info("Market scanner started")
        try:
            while self._running:
                try:
                    await self._scan()
                except Exception:
                    logger.exception("Market scan failed")
                await asyncio.sleep(SCAN_INTERVAL)
        finally:
            await self._client.aclose()

    def stop(self) -> None:
        self._running = False

    def report_health(self) -> float:
        """Return timestamp of last successful scan for watchdog."""
        return self._last_scan

    async def _scan(self) -> None:
        url = f"{self._gamma_url}/markets"
        params = {"closed": "false", "limit": "100"}
        resp = await self._client.get(url, params=params)
        resp.raise_for_status()
        raw_markets = resp.json()

        seen_ids: set[str] = set()
        for raw in raw_markets:
            market = _parse_market(raw, self._keywords, self._timeframes)
            if market is None:
                continue
            seen_ids.add(market.condition_id)
            if market.condition_id not in self.active_markets:
                self.active_markets[market.condition_id] = market
                logger.info("New market: %s", market.question)
                if self._on_new_market:
                    self._on_new_market(market)

        # Detect settled markets
        settled = set(self.active_markets.keys()) - seen_ids
        for cid in settled:
            logger.info("Market settled: %s", self.active_markets[cid].question)
            del self.active_markets[cid]
            if self._on_market_settled:
                self._on_market_settled(cid)

        self._last_scan = asyncio.get_event_loop().time()
        logger.debug("Scan complete: %d active markets", len(self.active_markets))
