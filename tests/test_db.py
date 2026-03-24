import pytest
import pytest_asyncio
from datetime import datetime, timezone

from src.db import Database


@pytest_asyncio.fixture
async def db(tmp_path):
    db_path = str(tmp_path / "test.db")
    database = Database(db_path)
    await database.initialize()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_initialize_creates_tables(db):
    tables = await db.get_table_names()
    expected = {"markets", "orders", "trades", "positions", "benchmark_trades", "snapshots", "pending_arb_legs"}
    assert expected.issubset(set(tables))


@pytest.mark.asyncio
async def test_insert_and_get_market(db, sample_market):
    await db.upsert_market(sample_market)
    result = await db.get_market(sample_market.condition_id)
    assert result is not None
    assert result.condition_id == sample_market.condition_id
    assert result.yes_token_id == sample_market.yes_token_id


@pytest.mark.asyncio
async def test_insert_order(db):
    order_id = await db.insert_order(
        order_id="ord_001", market_id="0xtest", side="YES", direction="BUY",
        price=0.35, size=10.0, order_type="FAK", strategy="arbitrage",
        linked_order_id="ord_002",
    )
    assert order_id == "ord_001"
    order = await db.get_order("ord_001")
    assert order["strategy"] == "arbitrage"
    assert order["linked_order_id"] == "ord_002"


@pytest.mark.asyncio
async def test_insert_trade_and_query(db):
    await db.insert_trade(
        trade_id="tr_001", order_id="ord_001", market_id="0xtest",
        side="YES", price=0.36, size=10.0, fee=0.056, realized_pnl=0.0,
    )
    trades = await db.get_trades(market_id="0xtest")
    assert len(trades) == 1
    assert trades[0]["fee"] == 0.056


@pytest.mark.asyncio
async def test_upsert_position(db):
    await db.upsert_position("0xtest", "YES", 10.0, 0.35, 0.40)
    pos = await db.get_positions()
    assert len(pos) == 1
    assert pos[0]["size"] == 10.0
    await db.upsert_position("0xtest", "YES", 20.0, 0.36, 0.42)
    pos = await db.get_positions()
    assert len(pos) == 1
    assert pos[0]["size"] == 20.0


@pytest.mark.asyncio
async def test_insert_benchmark_trade(db):
    await db.insert_benchmark_trade(
        trade_id="bt_001", market="BTC 5m", side="Down",
        direction="BUY", price=0.65, size=50.0,
    )
    trades = await db.get_benchmark_trades(limit=10)
    assert len(trades) == 1


@pytest.mark.asyncio
async def test_insert_snapshot(db):
    await db.insert_snapshot(
        period="1h",
        my_pnl=23.0, my_volume=500.0, my_trades=8, my_win_rate=0.63,
        oat_pnl=18.0, oat_volume=800.0, oat_trades=15, oat_win_rate=0.58,
        alpha=5.0,
    )
    snaps = await db.get_snapshots(period="1h", limit=1)
    assert len(snaps) == 1
    assert snaps[0]["alpha"] == 5.0
