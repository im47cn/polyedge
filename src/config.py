"""Application configuration loaded from YAML + environment variables."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, field_validator


class PolymarketConfig(BaseModel):
    chain_id: int = 137
    clob_url: str = "https://clob.polymarket.com"
    gamma_url: str = "https://gamma-api.polymarket.com"
    data_url: str = "https://data-api.polymarket.com"
    ws_url: str = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


class WalletConfig(BaseModel):
    signature_type: int = 0


class ArbitrageConfig(BaseModel):
    min_spread: float = 0.02
    max_size_usdc: float = 50.0

    @field_validator("min_spread")
    @classmethod
    def spread_in_range(cls, v: float) -> float:
        if not 0 < v < 1:
            raise ValueError(f"min_spread must be between 0 and 1, got {v}")
        return v


class DirectionalConfig(BaseModel):
    enabled: bool = True
    confidence_threshold: float = 0.7
    max_allocation_ratio: float = 0.10
    oat_signal_weight: float = 0.3
    ema_ticks: int = 20
    deviation_threshold: float = 2.0
    ob_imbalance_threshold: float = 2.0


class StrategyConfig(BaseModel):
    markets: list[str] = ["BTC", "ETH", "SOL", "XRP"]
    timeframes: list[str] = ["5m", "15m"]
    arbitrage: ArbitrageConfig = ArbitrageConfig()
    directional: DirectionalConfig = DirectionalConfig()


class RiskConfig(BaseModel):
    max_portfolio_exposure: float = 0.80
    max_single_market: float = 0.15
    max_directional_ratio: float = 0.10
    max_daily_loss: float = 0.05
    max_concurrent_markets: int = 10
    min_order_size_usdc: float = 1.0
    cooldown_after_loss: int = 300
    end_time_no_new_orders: int = 60
    end_time_cancel_orders: int = 30


class TelegramConfig(BaseModel):
    bot_token: str = ""
    chat_id: str = ""
    quiet_hours: list[int] = [23, 7]


class DashboardConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8080


class BenchmarkConfig(BaseModel):
    target_address: str = "0xd0d6053c3c37e727402d84c14069780d360993aa"
    poll_interval: int = 10
    snapshot_interval: int = 3600


class AppConfig(BaseModel):
    polymarket: PolymarketConfig = PolymarketConfig()
    wallet: WalletConfig = WalletConfig()
    strategy: StrategyConfig = StrategyConfig()
    risk: RiskConfig = RiskConfig()
    telegram: TelegramConfig = TelegramConfig()
    dashboard: DashboardConfig = DashboardConfig()
    benchmark: BenchmarkConfig = BenchmarkConfig()


def load_config(path: str = "config.yaml") -> AppConfig:
    config_path = Path(path)
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f) or {}
    else:
        data = {}

    if "telegram" not in data:
        data["telegram"] = {}
    data["telegram"]["bot_token"] = os.getenv("TELEGRAM_BOT_TOKEN", data.get("telegram", {}).get("bot_token", ""))
    data["telegram"]["chat_id"] = os.getenv("TELEGRAM_CHAT_ID", data.get("telegram", {}).get("chat_id", ""))

    return AppConfig(**data)
