# src/main.py
"""Application entry point: preflight, asyncio.gather, graceful shutdown."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import time

from dotenv import load_dotenv

from src.config import load_config
from src.db import Database
from src.market_scanner import MarketScanner
from src.price_stream import PriceStream
from src.opportunity import OpportunityDetector
from src.strategy.engine import StrategyEngine
from src.strategy.risk import RiskManager
from src.execution.order_builder import OrderBuilder
from src.execution.executor import OrderExecutor
from src.execution.heartbeat import HeartbeatManager
from src.positions.manager import PositionManager
from src.benchmark.tracker import BenchmarkTracker
from src.notifications.telegram import TelegramNotifier
from src.watchdog import Watchdog
from src.dashboard.server import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def preflight(client, config) -> None:
    """Run startup checks before trading begins."""
    # 1. Check server connectivity
    server_time = await client.get_server_time()
    drift = abs(time.time() - server_time)
    if drift > 30:
        raise RuntimeError(f"Clock drift too large: {drift:.1f}s")
    logger.info("Server connected, clock drift: %.1fs", drift)

    # 2. Check balance
    balance = await client.get_balance_allowance()
    logger.info("USDC balance: $%.2f", balance.get("usdc", 0))

    # 3. Token approvals (handled by py-clob-client if needed)
    logger.info("Preflight complete")


async def run_dashboard(app, host: str, port: int) -> None:
    import uvicorn
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    await server.serve()


async def main() -> None:
    load_dotenv()
    config = load_config()

    # Initialize components
    db = Database("bot.db")
    await db.initialize()

    notifier = TelegramNotifier(
        bot_token=config.telegram.bot_token,
        chat_id=config.telegram.chat_id,
        quiet_hours=tuple(config.telegram.quiet_hours),
    )

    # CLOB client
    try:
        from py_clob_client.client import ClobClient
        clob = ClobClient(
            host=config.polymarket.clob_url,
            key=os.environ.get("POLY_PRIVATE_KEY", ""),
            chain_id=config.polymarket.chain_id,
            signature_type=config.wallet.signature_type,
        )
        clob.set_api_creds(clob.create_or_derive_api_creds())
    except Exception as e:
        logger.error("CLOB client init failed: %s", e)
        logger.info("Running in READ-ONLY mode")
        clob = None

    # Preflight
    if clob:
        await preflight(clob, config)

    # Build executor early so we can run crash recovery before trading
    risk = RiskManager(config.risk, total_balance=1000.0)
    builder = OrderBuilder()
    executor = OrderExecutor(clob, builder, db, notifier)
    pos_mgr = PositionManager(db)

    # Crash recovery: complete any interrupted arbitrage pairs
    if clob:
        recovered = await executor.recover_pending_legs()
        if recovered:
            logger.info("Recovered %d pending arbitrage leg(s)", recovered)
            await notifier.important(f"Recovered {recovered} pending arbitrage leg(s) from crash")

    scanner = MarketScanner(config)
    stream = PriceStream(config)
    engine = StrategyEngine(config, scanner, stream, executor, risk)
    heartbeat = HeartbeatManager(clob, notifier, executor) if clob else None
    benchmark = BenchmarkTracker(config, db)

    # Watchdog
    watchdog = Watchdog(notifier, executor)
    watchdog.register("heartbeat", max_silence=15, critical=True)
    watchdog.register("price_stream", max_silence=30)
    watchdog.register("market_scanner", max_silence=120)
    watchdog.register("benchmark", max_silence=60)

    # Dashboard
    app = create_app(db)

    # Graceful shutdown
    shutdown_event = asyncio.Event()

    def handle_signal(sig):
        logger.info("Received %s, shutting down...", sig.name)
        shutdown_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, handle_signal, sig)

    # Launch all tasks
    tasks = [
        asyncio.create_task(scanner.run()),
        asyncio.create_task(stream.run()),
        asyncio.create_task(engine.run()),
        asyncio.create_task(benchmark.run()),
        asyncio.create_task(watchdog.run()),
        asyncio.create_task(run_dashboard(app, config.dashboard.host, config.dashboard.port)),
    ]
    if heartbeat:
        tasks.append(asyncio.create_task(heartbeat.run()))

    await notifier.important("Bot started")
    logger.info("All systems running. Dashboard: http://%s:%d",
                config.dashboard.host, config.dashboard.port)

    # Wait for shutdown signal
    await shutdown_event.wait()

    # Graceful shutdown
    logger.info("Shutting down...")
    engine.stop()
    scanner.stop()
    stream.stop()
    benchmark.stop()
    watchdog.stop()
    if heartbeat:
        heartbeat.stop()

    if clob:
        await executor.cancel_all()

    await pos_mgr.persist_all()
    await notifier.important("Bot stopped safely")
    await db.close()

    for task in tasks:
        task.cancel()

    logger.info("Shutdown complete")


if __name__ == "__main__":
    asyncio.run(main())
