import pytest
from pathlib import Path

from src.config import load_config, AppConfig


def test_load_config_from_yaml(tmp_path):
    yaml_content = """
polymarket:
  chain_id: 137
  clob_url: "https://clob.polymarket.com"
  gamma_url: "https://gamma-api.polymarket.com"
  data_url: "https://data-api.polymarket.com"
  ws_url: "wss://ws-subscriptions-clob.polymarket.com/ws/market"
wallet:
  signature_type: 0
strategy:
  markets: ["BTC"]
  timeframes: ["5m"]
  arbitrage:
    min_spread: 0.02
    max_size_usdc: 50.0
  directional:
    enabled: false
    confidence_threshold: 0.7
    max_allocation_ratio: 0.10
    oat_signal_weight: 0.3
    ema_ticks: 20
    deviation_threshold: 2.0
    ob_imbalance_threshold: 2.0
risk:
  max_portfolio_exposure: 0.80
  max_single_market: 0.15
  max_directional_ratio: 0.10
  max_daily_loss: 0.05
  max_concurrent_markets: 10
  min_order_size_usdc: 1.0
  cooldown_after_loss: 300
  end_time_no_new_orders: 60
  end_time_cancel_orders: 30
telegram:
  quiet_hours: [23, 7]
dashboard:
  host: "127.0.0.1"
  port: 8080
benchmark:
  target_address: "0xabc123"
  poll_interval: 10
  snapshot_interval: 3600
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content)
    config = load_config(str(config_file))
    assert isinstance(config, AppConfig)
    assert config.polymarket.chain_id == 137
    assert config.strategy.arbitrage.min_spread == 0.02
    assert config.risk.max_daily_loss == 0.05
    assert config.benchmark.target_address == "0xabc123"


def test_config_validates_spread_range(tmp_path):
    yaml_content = """
polymarket:
  chain_id: 137
  clob_url: "https://clob.polymarket.com"
  gamma_url: "https://gamma-api.polymarket.com"
  data_url: "https://data-api.polymarket.com"
  ws_url: "wss://ws-subscriptions-clob.polymarket.com/ws/market"
wallet:
  signature_type: 0
strategy:
  markets: ["BTC"]
  timeframes: ["5m"]
  arbitrage:
    min_spread: 1.5
    max_size_usdc: 50.0
  directional:
    enabled: false
    confidence_threshold: 0.7
    max_allocation_ratio: 0.10
    oat_signal_weight: 0.3
    ema_ticks: 20
    deviation_threshold: 2.0
    ob_imbalance_threshold: 2.0
risk:
  max_portfolio_exposure: 0.80
  max_single_market: 0.15
  max_directional_ratio: 0.10
  max_daily_loss: 0.05
  max_concurrent_markets: 10
  min_order_size_usdc: 1.0
  cooldown_after_loss: 300
  end_time_no_new_orders: 60
  end_time_cancel_orders: 30
telegram:
  quiet_hours: [23, 7]
dashboard:
  host: "127.0.0.1"
  port: 8080
benchmark:
  target_address: "0xabc123"
  poll_interval: 10
  snapshot_interval: 3600
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content)
    with pytest.raises(ValueError):
        load_config(str(config_file))
