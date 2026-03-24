import pytest
from datetime import datetime, timezone
from src.models import Market


@pytest.fixture
def sample_market() -> Market:
    return Market(
        condition_id="0xtest123",
        question="Will BTC go up in 5 minutes?",
        yes_token_id="tok_yes_123",
        no_token_id="tok_no_123",
        tick_size=0.01,
        neg_risk=False,
        end_time=datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc),
    )


@pytest.fixture
def neg_risk_market() -> Market:
    return Market(
        condition_id="0xneg456",
        question="BTC price range?",
        yes_token_id="tok_yes_456",
        no_token_id="tok_no_456",
        tick_size=0.001,
        neg_risk=True,
        end_time=datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc),
    )
