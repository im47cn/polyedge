# src/strategy/engine.py
"""Main strategy loop: consumes price data, emits trading signals."""

from __future__ import annotations

import asyncio
import logging

from src.config import AppConfig
from src.execution.executor import OrderExecutor
from src.market_scanner import MarketScanner
from src.opportunity import OpportunityDetector
from src.price_stream import PriceStream
from src.strategy.arbitrage import ArbitrageStrategy
from src.strategy.directional import DirectionalStrategy
from src.strategy.risk import RiskManager

logger = logging.getLogger(__name__)

EVAL_INTERVAL = 1.0  # seconds between strategy evaluations


class StrategyEngine:
    def __init__(self, config: AppConfig,
                 scanner: MarketScanner,
                 price_stream: PriceStream,
                 executor: OrderExecutor,
                 risk: RiskManager):
        self._config = config
        self._scanner = scanner
        self._stream = price_stream
        self._executor = executor
        self._risk = risk
        self._running = False

        detector = OpportunityDetector(
            min_spread=config.strategy.arbitrage.min_spread
        )
        self._arb = ArbitrageStrategy(
            detector, risk,
            max_size_usdc=config.strategy.arbitrage.max_size_usdc,
        )
        self._dir = DirectionalStrategy(
            risk,
            ema_ticks=config.strategy.directional.ema_ticks,
            deviation_threshold=config.strategy.directional.deviation_threshold,
            ob_imbalance_threshold=config.strategy.directional.ob_imbalance_threshold,
            confidence_threshold=config.strategy.directional.confidence_threshold,
        ) if config.strategy.directional.enabled else None

    async def run(self) -> None:
        self._running = True
        logger.info("Strategy engine started")
        while self._running:
            try:
                await self._evaluate_all()
            except Exception:
                logger.exception("Strategy evaluation error")
            await asyncio.sleep(EVAL_INTERVAL)

    def stop(self) -> None:
        self._running = False

    async def _evaluate_all(self) -> None:
        if self._executor.is_paused:
            return

        for market in self._scanner.active_markets.values():
            # Arbitrage
            signal = self._arb.evaluate(market, self._stream)
            if signal:
                logger.info("Arbitrage signal: %s spread=%.4f size=%.1f",
                            market.question, signal.spread, signal.max_size)
                await self._executor.execute_arbitrage(signal)

            # Directional
            if self._dir:
                dir_signal = self._dir.evaluate(market, self._stream)
                if dir_signal:
                    yes_book = self._stream.get_book(market.yes_token_id)
                    price = yes_book.best_ask[0] if yes_book and yes_book.best_ask else 0
                    if price > 0:
                        logger.info("Directional signal: %s %s conf=%.2f",
                                    market.question, dir_signal.side, dir_signal.confidence)
                        await self._executor.execute_directional(
                            dir_signal, dir_signal.suggested_size, price
                        )
