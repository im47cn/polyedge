# tests/test_dashboard.py
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from src.dashboard.server import create_app
from src.db import Database


@pytest_asyncio.fixture
async def app(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    await db.initialize()
    app = create_app(db)
    yield app
    await db.close()


@pytest.mark.asyncio
async def test_get_status(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "total_pnl" in data
        assert "daily_pnl" in data


@pytest.mark.asyncio
async def test_get_positions(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/positions")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_get_trades(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/trades")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)
