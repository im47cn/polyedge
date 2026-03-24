# src/dashboard/server.py
"""FastAPI dashboard server with REST API and static frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from src.db import Database

STATIC_DIR = Path(__file__).parent / "static"


def create_app(db: Database) -> FastAPI:
    app = FastAPI(title="Polymarket Bot Dashboard")

    @app.get("/api/status")
    async def get_status():
        total_pnl = await db.get_total_pnl()
        daily_pnl = await db.get_daily_pnl()
        positions = await db.get_positions()
        return {
            "total_pnl": total_pnl,
            "daily_pnl": daily_pnl,
            "active_positions": len(positions),
            "status": "running",
        }

    @app.get("/api/positions")
    async def get_positions():
        return await db.get_positions()

    @app.get("/api/trades")
    async def get_trades(limit: int = 50):
        return await db.get_trades(limit=limit)

    @app.get("/api/snapshots")
    async def get_snapshots(period: str = "1h", limit: int = 24):
        return await db.get_snapshots(period=period, limit=limit)

    @app.get("/api/benchmark")
    async def get_benchmark(limit: int = 50):
        return await db.get_benchmark_trades(limit=limit)

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app
