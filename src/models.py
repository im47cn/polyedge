"""Shared data structures used across all modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal


@dataclass(frozen=True)
class Market:
    condition_id: str
    question: str
    yes_token_id: str
    no_token_id: str
    tick_size: float
    neg_risk: bool
    end_time: datetime


@dataclass(frozen=True)
class Opportunity:
    market: Market
    type: Literal["arbitrage", "directional"]
    yes_ask: float
    no_ask: float
    spread: float
    confidence: float
    timestamp: datetime


@dataclass(frozen=True)
class ArbitrageSignal:
    market: Market
    yes_price: float
    no_price: float
    spread: float
    max_size: float
    expected_profit: float


@dataclass(frozen=True)
class DirectionalSignal:
    market: Market
    side: Literal["YES", "NO"]
    confidence: float
    indicators: dict
    suggested_size: float


@dataclass
class Position:
    market_id: str
    side: str
    size: float = 0.0
    avg_entry: float = 0.0
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class PerformanceSnapshot:
    period: str
    timestamp: datetime
    my_pnl: float = 0.0
    my_volume: float = 0.0
    my_trades: int = 0
    my_win_rate: float = 0.0
    oat_pnl: float = 0.0
    oat_volume: float = 0.0
    oat_trades: int = 0
    oat_win_rate: float = 0.0
    pnl_delta: float = 0.0
    alpha: float = 0.0
