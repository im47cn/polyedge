import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from src.market_scanner import MarketScanner, _parse_market
from src.config import load_config


def test_parse_market_valid():
    raw = {
        "conditionId": "0xabc",
        "question": "Will Bitcoin go up in 5 minutes?",
        "clobTokenIds": '["tok_yes", "tok_no"]',
        "minimumTickSize": "0.01",
        "negRisk": False,
        "endDate": "2026-03-25T00:00:00Z",
        "closed": False,
    }
    market = _parse_market(raw)
    assert market is not None
    assert market.condition_id == "0xabc"
    assert market.yes_token_id == "tok_yes"
    assert market.no_token_id == "tok_no"


def test_parse_market_filters_non_crypto():
    raw = {
        "conditionId": "0xabc",
        "question": "Will the Lakers win tonight?",
        "clobTokenIds": '["tok_yes", "tok_no"]',
        "minimumTickSize": "0.01",
        "negRisk": False,
        "endDate": "2026-03-25T00:00:00Z",
        "closed": False,
    }
    market = _parse_market(raw, crypto_keywords=["BTC", "ETH"], timeframes=["5m"])
    assert market is None


def test_parse_market_filters_closed():
    raw = {
        "conditionId": "0xabc",
        "question": "BTC up in 5m?",
        "clobTokenIds": '["tok_yes", "tok_no"]',
        "minimumTickSize": "0.01",
        "negRisk": False,
        "endDate": "2026-03-25T00:00:00Z",
        "closed": True,
    }
    market = _parse_market(raw, crypto_keywords=["BTC"], timeframes=["5m"])
    assert market is None
