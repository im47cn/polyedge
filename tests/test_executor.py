# tests/test_executor.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

from src.execution.executor import OrderExecutor
from src.execution.order_builder import OrderBuilder
from src.models import ArbitrageSignal, Market


@pytest.fixture
def market():
    return Market(
        condition_id="0x1", question="BTC 5m",
        yes_token_id="y1", no_token_id="n1",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )


@pytest.fixture
def mock_clob_client():
    client = AsyncMock()
    return client


@pytest.fixture
def executor(mock_clob_client):
    db = AsyncMock()
    notifier = AsyncMock()
    return OrderExecutor(
        client=mock_clob_client,
        builder=OrderBuilder(),
        db=db,
        notifier=notifier,
    )


@pytest.mark.asyncio
async def test_execute_arbitrage_both_legs_filled(executor, market, mock_clob_client):
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    mock_clob_client.post_order.side_effect = [
        MagicMock(order_id="ord_yes", filled_size=50.0, status="FILLED"),
        MagicMock(order_id="ord_no", filled_size=50.0, status="FILLED"),
    ]
    result = await executor.execute_arbitrage(signal)
    assert result["yes_filled"] == 50.0
    assert result["no_filled"] == 50.0
    assert result["imbalance"] == 0.0


@pytest.mark.asyncio
async def test_execute_arbitrage_single_leg_triggers_alert(executor, market, mock_clob_client):
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    mock_clob_client.post_order.side_effect = [
        MagicMock(order_id="ord_yes", filled_size=50.0, status="FILLED"),
        MagicMock(order_id="ord_no", filled_size=0.0, status="CANCELLED"),
    ]
    result = await executor.execute_arbitrage(signal)
    assert result["yes_filled"] == 50.0
    assert result["no_filled"] == 0.0
    # Notifier should be called for single-leg alert
    executor._notifier.critical.assert_called_once()


@pytest.mark.asyncio
async def test_executor_pause_and_resume(executor):
    executor.pause()
    assert executor.is_paused
    executor.resume()
    assert not executor.is_paused
