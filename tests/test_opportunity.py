import pytest
from datetime import datetime, timezone
from src.opportunity import OpportunityDetector
from src.models import Market


@pytest.fixture
def detector():
    return OpportunityDetector(min_spread=0.02)


@pytest.fixture
def market():
    return Market(
        condition_id="0x1", question="BTC 5m up?", yes_token_id="y1", no_token_id="n1",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )


def test_detects_arbitrage_opportunity(detector, market):
    opp = detector.evaluate(market, yes_ask=0.35, no_ask=0.63,
                            yes_ask_size=100, no_ask_size=80)
    assert opp is not None
    assert opp.type == "arbitrage"
    assert abs(opp.spread - 0.02) < 1e-9


def test_no_opportunity_when_spread_too_small(detector, market):
    opp = detector.evaluate(market, yes_ask=0.40, no_ask=0.61,
                            yes_ask_size=100, no_ask_size=80)
    assert opp is None


def test_spread_exactly_at_threshold(detector, market):
    opp = detector.evaluate(market, yes_ask=0.48, no_ask=0.50,
                            yes_ask_size=50, no_ask_size=50)
    assert opp is not None


def test_max_size_is_min_of_both_sides(detector, market):
    opp = detector.evaluate(market, yes_ask=0.30, no_ask=0.65,
                            yes_ask_size=100, no_ask_size=30)
    assert opp is not None
    assert opp.spread == pytest.approx(0.05)
    sig = detector.to_arbitrage_signal(opp, min_size=min(100, 30))
    assert sig.max_size == 30


def test_calculates_expected_profit(detector, market):
    opp = detector.evaluate(market, yes_ask=0.35, no_ask=0.63,
                            yes_ask_size=100, no_ask_size=80)
    min_size = min(100, 80)
    sig = detector.to_arbitrage_signal(opp, min_size=min_size)
    fee = (0.35 + 0.63) * 0.0156 * 80
    expected = 0.02 * 80 - fee
    assert sig.expected_profit == pytest.approx(expected, abs=0.01)
