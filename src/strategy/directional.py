# src/strategy/directional.py
"""Directional strategy: momentum + order book imbalance + Oat signal."""

from __future__ import annotations

import logging
import math
from collections import deque

from src.models import DirectionalSignal, Market
from src.price_stream import PriceStream, OrderBook
from src.strategy.risk import RiskManager

logger = logging.getLogger(__name__)


class DirectionalStrategy:
    def __init__(self, risk: RiskManager,
                 ema_ticks: int = 20,
                 deviation_threshold: float = 2.0,
                 ob_imbalance_threshold: float = 2.0,
                 confidence_threshold: float = 0.7):
        self._risk = risk
        self._ema_ticks = ema_ticks
        self._dev_threshold = deviation_threshold
        self._ob_threshold = ob_imbalance_threshold
        self._conf_threshold = confidence_threshold
        # Price history per token
        self._price_history: dict[str, deque[float]] = {}

    def record_price(self, token_id: str, price: float) -> None:
        if token_id not in self._price_history:
            self._price_history[token_id] = deque(maxlen=self._ema_ticks * 2)
        self._price_history[token_id].append(price)

    def evaluate(self, market: Market,
                 price_stream: PriceStream) -> DirectionalSignal | None:
        """Evaluate directional opportunity based on momentum and OB imbalance."""
        yes_book = price_stream.get_book(market.yes_token_id)
        if not yes_book or not yes_book.best_ask:
            return None

        indicators = {}
        scores = []

        # 1. Price momentum (EMA deviation)
        history = self._price_history.get(market.yes_token_id, deque())
        if len(history) >= self._ema_ticks:
            prices = list(history)
            ema = sum(prices[-self._ema_ticks:]) / self._ema_ticks
            std = math.sqrt(sum((p - ema) ** 2 for p in prices[-self._ema_ticks:]) / self._ema_ticks)
            if std > 0:
                current = prices[-1]
                z_score = (current - ema) / std
                momentum_score = min(abs(z_score) / self._dev_threshold, 1.0)
                indicators["momentum"] = momentum_score
                indicators["z_score"] = z_score
                scores.append(momentum_score)

        # 2. Order book imbalance
        bid_vol = sum(s for _, s in (yes_book.bids or []))
        ask_vol = sum(s for _, s in (yes_book.asks or []))
        if ask_vol > 0:
            ratio = bid_vol / ask_vol
            if ratio > self._ob_threshold or ratio < 1.0 / self._ob_threshold:
                ob_score = min(abs(ratio - 1.0) / self._ob_threshold, 1.0)
                indicators["ob_imbalance"] = ob_score
                indicators["ob_ratio"] = ratio
                scores.append(ob_score)

        if not scores:
            return None

        confidence = sum(scores) / len(scores)
        if confidence < self._conf_threshold:
            return None

        # Determine direction
        z = indicators.get("z_score", 0)
        ob_ratio = indicators.get("ob_ratio", 1.0)
        side = "YES" if (z > 0 or ob_ratio > 1) else "NO"

        signal = DirectionalSignal(
            market=market,
            side=side,
            confidence=confidence,
            indicators=indicators,
            suggested_size=10.0,  # Will be adjusted by risk manager
        )

        check = self._risk.check_directional(signal)
        if not check.approved:
            return None

        return DirectionalSignal(
            market=market,
            side=side,
            confidence=confidence,
            indicators=indicators,
            suggested_size=check.adjusted_size,
        )
