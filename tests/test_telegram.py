# tests/test_telegram.py
import pytest
from unittest.mock import AsyncMock, patch
from datetime import datetime

from src.notifications.telegram import TelegramNotifier


@pytest.fixture
def notifier():
    return TelegramNotifier(bot_token="fake_token", chat_id="12345",
                            quiet_hours=(23, 7))


@pytest.mark.asyncio
async def test_critical_always_sends(notifier):
    with patch.object(notifier, "_send", new_callable=AsyncMock) as mock:
        await notifier.critical("test alert")
        mock.assert_called_once()


@pytest.mark.asyncio
async def test_routine_suppressed_in_quiet_hours(notifier):
    with patch.object(notifier, "_send", new_callable=AsyncMock) as mock:
        with patch("src.notifications.telegram._current_hour", return_value=2):
            await notifier.routine("hourly summary")
            mock.assert_not_called()


@pytest.mark.asyncio
async def test_routine_sends_outside_quiet_hours(notifier):
    with patch.object(notifier, "_send", new_callable=AsyncMock) as mock:
        with patch("src.notifications.telegram._current_hour", return_value=14):
            await notifier.routine("hourly summary")
            mock.assert_called_once()


@pytest.mark.asyncio
async def test_important_sends_always(notifier):
    with patch.object(notifier, "_send", new_callable=AsyncMock) as mock:
        await notifier.important("big trade")
        mock.assert_called_once()
