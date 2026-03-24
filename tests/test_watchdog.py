# tests/test_watchdog.py
import pytest
import time
from unittest.mock import AsyncMock

from src.watchdog import Watchdog


@pytest.mark.asyncio
async def test_detects_unhealthy_component():
    notifier = AsyncMock()
    executor = AsyncMock()
    wd = Watchdog(notifier=notifier, executor=executor)

    # Register component that was healthy 20s ago (>15s threshold for heartbeat)
    wd.register("heartbeat", max_silence=15, critical=True)
    wd.report_health("heartbeat", time.time() - 20)

    await wd.check_once()
    notifier.critical.assert_called_once()


@pytest.mark.asyncio
async def test_healthy_component_no_alert():
    notifier = AsyncMock()
    wd = Watchdog(notifier=notifier)
    wd.register("price_stream", max_silence=30)
    wd.report_health("price_stream", time.time())

    await wd.check_once()
    notifier.critical.assert_not_called()
    notifier.important.assert_not_called()
