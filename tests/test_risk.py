import pytest
from datetime import datetime, timezone, timedelta
from src.strategy.risk import RiskManager
from src.config import RiskConfig
from src.models import Market, ArbitrageSignal, DirectionalSignal


@pytest.fixture
def risk_mgr():
    config = RiskConfig(
        max_portfolio_exposure=0.80, max_single_market=0.15,
        max_directional_ratio=0.10, max_daily_loss=0.05,
        max_concurrent_markets=3, min_order_size_usdc=1.0,
        cooldown_after_loss=300, end_time_no_new_orders=60, end_time_cancel_orders=30,
    )
    return RiskManager(config, total_balance=1000.0)


@pytest.fixture
def market_soon():
    return Market(
        condition_id="0xsoon", question="BTC 5m", yes_token_id="y", no_token_id="n",
        tick_size=0.01, neg_risk=False,
        end_time=datetime.now(timezone.utc) + timedelta(seconds=30),
    )


def test_approve_order_within_limits(risk_mgr, sample_market):
    sig = ArbitrageSignal(
        market=sample_market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50, expected_profit=1.0,
    )
    result = risk_mgr.check_arbitrage(sig)
    assert result.approved


def test_reject_when_daily_loss_exceeded(risk_mgr, sample_market):
    risk_mgr.record_daily_loss(60.0)
    sig = ArbitrageSignal(
        market=sample_market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=10, expected_profit=0.2,
    )
    result = risk_mgr.check_arbitrage(sig)
    assert not result.approved
    assert "daily_loss" in result.reason


def test_reject_when_market_ending_soon(risk_mgr, market_soon):
    sig = ArbitrageSignal(
        market=market_soon, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=10, expected_profit=0.2,
    )
    result = risk_mgr.check_arbitrage(sig)
    assert not result.approved
    assert "end_time" in result.reason


def test_reject_when_too_many_markets(risk_mgr, sample_market):
    for i in range(3):
        m = Market(
            condition_id=f"0x{i}", question=f"m{i}", yes_token_id=f"y{i}",
            no_token_id=f"n{i}", tick_size=0.01, neg_risk=False,
            end_time=datetime(2026, 12, 31, tzinfo=timezone.utc),
        )
        risk_mgr.record_market_exposure(m.condition_id, 100.0)
    sig = ArbitrageSignal(
        market=sample_market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=10, expected_profit=0.2,
    )
    result = risk_mgr.check_arbitrage(sig)
    assert not result.approved
    assert "concurrent" in result.reason


def test_reject_directional_when_over_ratio(risk_mgr, sample_market):
    sig = DirectionalSignal(
        market=sample_market, side="YES", confidence=0.8,
        indicators={}, suggested_size=200.0,
    )
    result = risk_mgr.check_directional(sig)
    assert result.approved
    assert result.adjusted_size <= 100.0
