from datetime import datetime, timezone
from src.models import Market, Opportunity, ArbitrageSignal, DirectionalSignal


def test_market_creation():
    m = Market(
        condition_id="0xabc",
        question="BTC up in 5m?",
        yes_token_id="tok_yes",
        no_token_id="tok_no",
        tick_size=0.01,
        neg_risk=False,
        end_time=datetime(2026, 3, 24, 12, 0, tzinfo=timezone.utc),
    )
    assert m.condition_id == "0xabc"
    assert m.tick_size == 0.01


def test_opportunity_spread():
    m = Market(
        condition_id="0x1", question="test", yes_token_id="y", no_token_id="n",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 3, 24, 12, 0, tzinfo=timezone.utc),
    )
    opp = Opportunity(
        market=m, type="arbitrage", yes_ask=0.35, no_ask=0.63,
        spread=0.02, confidence=1.0, timestamp=datetime.now(timezone.utc),
    )
    assert opp.spread == 0.02
    assert opp.type == "arbitrage"


def test_arbitrage_signal_expected_profit():
    m = Market(
        condition_id="0x1", question="test", yes_token_id="y", no_token_id="n",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 3, 24, 12, 0, tzinfo=timezone.utc),
    )
    sig = ArbitrageSignal(
        market=m, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=100.0, expected_profit=2.0,
    )
    assert sig.expected_profit == sig.spread * sig.max_size


def test_directional_signal_confidence_bounds():
    m = Market(
        condition_id="0x1", question="test", yes_token_id="y", no_token_id="n",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 3, 24, 12, 0, tzinfo=timezone.utc),
    )
    sig = DirectionalSignal(
        market=m, side="YES", confidence=0.85,
        indicators={"momentum": 0.6, "ob_imbalance": 0.9}, suggested_size=10.0,
    )
    assert 0.0 <= sig.confidence <= 1.0
    assert sig.side in ("YES", "NO")
