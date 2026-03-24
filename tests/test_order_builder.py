import pytest
from datetime import datetime, timezone
from src.execution.order_builder import OrderBuilder
from src.models import Market, ArbitrageSignal, DirectionalSignal


@pytest.fixture
def builder():
    return OrderBuilder()


def test_align_price_to_tick(builder):
    assert builder.align_price(0.353, 0.01) == 0.35
    assert builder.align_price(0.355, 0.01) == 0.36
    assert builder.align_price(0.6789, 0.001) == 0.679


def test_build_arbitrage_pair(builder, sample_market):
    signal = ArbitrageSignal(
        market=sample_market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    yes_params, no_params = builder.build_arbitrage_pair(signal)
    assert yes_params["token_id"] == sample_market.yes_token_id
    assert yes_params["price"] == 0.35
    assert yes_params["size"] == 50.0
    assert yes_params["side"] == "BUY"
    assert no_params["token_id"] == sample_market.no_token_id
    assert no_params["price"] == 0.63
    assert no_params["side"] == "BUY"


def test_build_arbitrage_aligns_price(builder):
    market = Market(
        condition_id="0x1", question="test",
        yes_token_id="y", no_token_id="n",
        tick_size=0.1, neg_risk=False,
        end_time=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    yes_params, no_params = builder.build_arbitrage_pair(signal)
    assert yes_params["price"] == 0.4
    assert no_params["price"] == 0.6


def test_build_directional(builder, sample_market):
    signal = DirectionalSignal(
        market=sample_market, side="YES", confidence=0.8,
        indicators={}, suggested_size=25.0,
    )
    params = builder.build_directional(signal, size=25.0, price=0.40)
    assert params["token_id"] == sample_market.yes_token_id
    assert params["side"] == "BUY"
    assert params["size"] == 25.0


def test_neg_risk_flag_set(builder, neg_risk_market):
    signal = ArbitrageSignal(
        market=neg_risk_market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=10.0, expected_profit=0.2,
    )
    yes_params, _ = builder.build_arbitrage_pair(signal)
    assert yes_params["neg_risk"] is True
