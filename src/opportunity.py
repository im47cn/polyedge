"""Detects arbitrage and directional opportunities from order book data."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from src.models import Market, Opportunity, ArbitrageSignal

logger = logging.getLogger(__name__)

TAKER_FEE_RATE = 0.0156


class OpportunityDetector:
    def __init__(self, min_spread: float = 0.02):
        self._min_spread = min_spread

    def evaluate(self, market: Market, yes_ask: float, no_ask: float,
                 yes_ask_size: float, no_ask_size: float) -> Opportunity | None:
        spread = 1.0 - yes_ask - no_ask
        if spread < self._min_spread:
            return None
        return Opportunity(
            market=market, type="arbitrage", yes_ask=yes_ask, no_ask=no_ask,
            spread=spread, confidence=1.0, timestamp=datetime.now(timezone.utc),
        )

    def to_arbitrage_signal(self, opp: Opportunity, min_size: float) -> ArbitrageSignal:
        total_cost = opp.yes_ask + opp.no_ask
        fee_per_share = total_cost * TAKER_FEE_RATE
        net_profit_per_share = opp.spread - fee_per_share
        expected_profit = net_profit_per_share * min_size
        return ArbitrageSignal(
            market=opp.market, yes_price=opp.yes_ask, no_price=opp.no_ask,
            spread=opp.spread, max_size=min_size, expected_profit=expected_profit,
        )
