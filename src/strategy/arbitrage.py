# src/strategy/arbitrage.py
"""Arbitrage strategy: evaluates and sizes dual-sided opportunities."""

from __future__ import annotations

import logging

from src.models import ArbitrageSignal, Market
from src.opportunity import OpportunityDetector
from src.price_stream import PriceStream
from src.strategy.risk import RiskManager

logger = logging.getLogger(__name__)


class ArbitrageStrategy:
    def __init__(self, detector: OpportunityDetector, risk: RiskManager,
                 max_size_usdc: float = 50.0):
        self._detector = detector
        self._risk = risk
        self._max_size = max_size_usdc

    def evaluate(self, market: Market,
                 price_stream: PriceStream) -> ArbitrageSignal | None:
        """Check if an arbitrage opportunity exists for the given market."""
        yes_book = price_stream.get_book(market.yes_token_id)
        no_book = price_stream.get_book(market.no_token_id)

        if not yes_book or not no_book:
            return None
        if not yes_book.best_ask or not no_book.best_ask:
            return None

        yes_ask_price, yes_ask_size = yes_book.best_ask
        no_ask_price, no_ask_size = no_book.best_ask

        opp = self._detector.evaluate(
            market, yes_ask_price, no_ask_price,
            yes_ask_size, no_ask_size,
        )
        if opp is None:
            return None

        min_size = min(yes_ask_size, no_ask_size)
        signal = self._detector.to_arbitrage_signal(opp, min_size)

        # Cap size
        if signal.max_size * (signal.yes_price + signal.no_price) > self._max_size:
            capped = self._max_size / (signal.yes_price + signal.no_price)
            signal = ArbitrageSignal(
                market=signal.market,
                yes_price=signal.yes_price,
                no_price=signal.no_price,
                spread=signal.spread,
                max_size=capped,
                expected_profit=signal.spread * capped,
            )

        # Risk check
        check = self._risk.check_arbitrage(signal)
        if not check.approved:
            logger.debug("Arbitrage rejected: %s", check.reason)
            return None

        return signal
