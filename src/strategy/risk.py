"""Risk manager: validates every order against configurable limits."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from src.config import RiskConfig
from src.models import ArbitrageSignal, DirectionalSignal

logger = logging.getLogger(__name__)


@dataclass
class RiskCheckResult:
    approved: bool
    reason: str = ""
    adjusted_size: float = 0.0


class RiskManager:
    def __init__(self, config: RiskConfig, total_balance: float):
        self._config = config
        self._total_balance = total_balance
        self._daily_loss: float = 0.0
        self._market_exposure: dict[str, float] = {}
        self._last_loss_time: float = 0.0
        self._paused: bool = False

    @property
    def is_paused(self) -> bool:
        if self._paused:
            if time.time() - self._last_loss_time > self._config.cooldown_after_loss:
                self._paused = False
                logger.info("Cooldown expired, resuming trading")
        return self._paused

    def update_balance(self, balance: float) -> None:
        self._total_balance = balance

    def record_daily_loss(self, loss: float) -> None:
        self._daily_loss = loss
        if loss / self._total_balance > self._config.max_daily_loss:
            self._paused = True
            self._last_loss_time = time.time()

    def record_market_exposure(self, market_id: str, exposure: float) -> None:
        if exposure <= 0:
            self._market_exposure.pop(market_id, None)
        else:
            self._market_exposure[market_id] = exposure

    def reset_daily(self) -> None:
        self._daily_loss = 0.0
        self._paused = False

    def check_arbitrage(self, signal: ArbitrageSignal) -> RiskCheckResult:
        return self._check_common(signal.market, signal.max_size,
                                  signal.yes_price * signal.max_size)

    def check_directional(self, signal: DirectionalSignal) -> RiskCheckResult:
        max_dir = self._total_balance * self._config.max_directional_ratio
        adjusted = min(signal.suggested_size, max_dir)
        result = self._check_common(signal.market, adjusted, adjusted)
        if result.approved:
            result.adjusted_size = adjusted
        return result

    def _check_common(self, market, size: float, usdc_value: float) -> RiskCheckResult:
        if self.is_paused:
            return RiskCheckResult(False, "daily_loss_cooldown")
        if self._daily_loss / self._total_balance > self._config.max_daily_loss:
            return RiskCheckResult(False, "daily_loss_exceeded")
        now = datetime.now(timezone.utc)
        seconds_left = (market.end_time - now).total_seconds()
        if seconds_left < self._config.end_time_no_new_orders:
            return RiskCheckResult(False, "end_time_too_close")
        active_markets = {mid for mid, exp in self._market_exposure.items() if exp > 0}
        if market.condition_id not in active_markets and \
                len(active_markets) >= self._config.max_concurrent_markets:
            return RiskCheckResult(False, "max_concurrent_markets")
        current = self._market_exposure.get(market.condition_id, 0)
        if (current + usdc_value) / self._total_balance > self._config.max_single_market:
            return RiskCheckResult(False, "single_market_exposure")
        total_exposure = sum(self._market_exposure.values()) + usdc_value
        if total_exposure / self._total_balance > self._config.max_portfolio_exposure:
            return RiskCheckResult(False, "portfolio_exposure")
        if usdc_value < self._config.min_order_size_usdc:
            return RiskCheckResult(False, "below_min_order_size")
        return RiskCheckResult(True, "approved", adjusted_size=size)
