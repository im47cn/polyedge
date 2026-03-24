# tests/test_position_manager.py
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock

from src.positions.manager import PositionManager


@pytest_asyncio.fixture
async def pos_mgr(tmp_path):
    from src.db import Database
    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    mgr = PositionManager(db)
    yield mgr
    await db.close()


@pytest.mark.asyncio
async def test_update_position_on_fill(pos_mgr):
    await pos_mgr.on_fill("0x1", "YES", price=0.35, size=50.0)
    pos = pos_mgr.get_position("0x1", "YES")
    assert pos.size == 50.0
    assert pos.avg_entry == 0.35


@pytest.mark.asyncio
async def test_update_position_averages_cost(pos_mgr):
    await pos_mgr.on_fill("0x1", "YES", price=0.30, size=100.0)
    await pos_mgr.on_fill("0x1", "YES", price=0.40, size=100.0)
    pos = pos_mgr.get_position("0x1", "YES")
    assert pos.size == 200.0
    assert pos.avg_entry == pytest.approx(0.35)


@pytest.mark.asyncio
async def test_get_total_exposure(pos_mgr):
    await pos_mgr.on_fill("0x1", "YES", price=0.35, size=50.0)
    await pos_mgr.on_fill("0x2", "NO", price=0.60, size=30.0)
    exposure = pos_mgr.get_total_exposure()
    assert exposure == pytest.approx(0.35 * 50 + 0.60 * 30)


@pytest.mark.asyncio
async def test_market_exposure(pos_mgr):
    await pos_mgr.on_fill("0x1", "YES", price=0.35, size=50.0)
    await pos_mgr.on_fill("0x1", "NO", price=0.63, size=48.0)
    exposure = pos_mgr.get_market_exposure("0x1")
    assert exposure == pytest.approx(0.35 * 50 + 0.63 * 48)
