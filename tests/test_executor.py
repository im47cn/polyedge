# tests/test_executor.py
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone

from src.execution.executor import OrderExecutor
from src.execution.order_builder import OrderBuilder
from src.models import ArbitrageSignal, Market
from src.db import Database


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


# --- WAL / Pending Leg Recovery Tests ---


@pytest.mark.asyncio
async def test_wal_saved_before_first_leg(executor, market, mock_clob_client):
    """WAL record must be persisted BEFORE the first leg is submitted."""
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    call_order = []
    executor._db.insert_pending_arb_leg = AsyncMock(
        side_effect=lambda **kw: call_order.append("wal_insert")
    )
    mock_clob_client.post_order.side_effect = [
        lambda *a, **kw: call_order.append("post_yes") or MagicMock(filled_size=50.0),
        lambda *a, **kw: call_order.append("post_no") or MagicMock(filled_size=50.0),
    ]
    await executor.execute_arbitrage(signal)
    assert call_order[0] == "wal_insert", "WAL must be written before first order"


@pytest.mark.asyncio
async def test_wal_cleared_after_both_legs(executor, market, mock_clob_client):
    """WAL record must be deleted after both legs complete."""
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    mock_clob_client.post_order.side_effect = [
        MagicMock(filled_size=50.0),
        MagicMock(filled_size=50.0),
    ]
    await executor.execute_arbitrage(signal)
    executor._db.delete_pending_arb_leg.assert_called_once()


@pytest.mark.asyncio
async def test_wal_cleared_when_yes_not_filled(executor, market, mock_clob_client):
    """If YES doesn't fill, no exposure — WAL should be cleaned up."""
    signal = ArbitrageSignal(
        market=market, yes_price=0.35, no_price=0.63,
        spread=0.02, max_size=50.0, expected_profit=1.0,
    )
    mock_clob_client.post_order.side_effect = [
        MagicMock(filled_size=0.0),  # YES not filled
    ]
    result = await executor.execute_arbitrage(signal)
    assert result["yes_filled"] == 0.0
    executor._db.delete_pending_arb_leg.assert_called_once()


@pytest_asyncio.fixture
async def real_db(tmp_path):
    """Real DB for integration-style recovery tests."""
    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_recover_pending_legs_submits_missing_leg(real_db, mock_clob_client):
    """Recovery should submit the pending NO leg and clear the WAL."""
    await real_db.insert_pending_arb_leg(
        arb_id="arb_crashed",
        market_id="0x1",
        filled_side="YES",
        filled_size=50.0,
        filled_price=0.35,
        pending_side="NO",
        pending_token_id="tok_no",
        pending_price=0.63,
        pending_size=50.0,
        neg_risk=False,
    )
    mock_clob_client.post_order.return_value = MagicMock(filled_size=50.0)
    notifier = AsyncMock()
    executor = OrderExecutor(mock_clob_client, OrderBuilder(), real_db, notifier)

    recovered = await executor.recover_pending_legs()
    assert recovered == 1

    # WAL should be empty now
    remaining = await real_db.get_pending_arb_legs()
    assert len(remaining) == 0

    # Should have sent the right order params
    call_args = mock_clob_client.post_order.call_args[0][0]
    assert call_args["token_id"] == "tok_no"
    assert call_args["price"] == 0.63
    assert call_args["size"] == 50.0


@pytest.mark.asyncio
async def test_recover_pending_legs_max_retries(real_db, mock_clob_client):
    """After MAX_RECOVERY_RETRIES, the leg should be marked failed."""
    await real_db.insert_pending_arb_leg(
        arb_id="arb_stuck",
        market_id="0x1",
        filled_side="YES",
        filled_size=50.0,
        filled_price=0.35,
        pending_side="NO",
        pending_token_id="tok_no",
        pending_price=0.63,
        pending_size=50.0,
        neg_risk=False,
    )
    # Simulate 3 prior retries
    await real_db.update_pending_arb_leg("arb_stuck", "pending", retry_count=3)

    notifier = AsyncMock()
    executor = OrderExecutor(mock_clob_client, OrderBuilder(), real_db, notifier)

    recovered = await executor.recover_pending_legs()
    assert recovered == 0

    # Should be marked failed
    remaining = await real_db.get_pending_arb_legs()
    assert len(remaining) == 0  # no longer 'pending'
    notifier.critical.assert_called_once()
