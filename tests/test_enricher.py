# tests/test_enricher.py
import pytest

from src.benchmark.enricher import SignalEnricher
from src.models import DirectionalSignal, Market
from datetime import datetime, timezone


@pytest.fixture
def enricher():
    return SignalEnricher(oat_weight=0.3)


@pytest.fixture
def market():
    return Market(
        condition_id="0x1", question="BTC 5m",
        yes_token_id="y", no_token_id="n",
        tick_size=0.01, neg_risk=False,
        end_time=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )


def test_enricher_boosts_aligned_signal(enricher, market):
    signal = DirectionalSignal(
        market=market, side="YES", confidence=0.6,
        indicators={"momentum": 0.5}, suggested_size=10.0,
    )
    # Oat is also buying YES
    oat_trades = [
        {"market": "BTC 5m", "side": "Up", "direction": "BUY", "size": 50},
        {"market": "BTC 5m", "side": "Up", "direction": "BUY", "size": 30},
    ]
    enriched = enricher.enrich(signal, oat_trades)
    assert enriched.confidence > signal.confidence
    assert "oat_alignment" in enriched.indicators


def test_enricher_does_not_boost_misaligned(enricher, market):
    signal = DirectionalSignal(
        market=market, side="YES", confidence=0.6,
        indicators={"momentum": 0.5}, suggested_size=10.0,
    )
    # Oat is buying NO (Down)
    oat_trades = [
        {"market": "BTC 5m", "side": "Down", "direction": "BUY", "size": 50},
    ]
    enriched = enricher.enrich(signal, oat_trades)
    assert enriched.confidence == signal.confidence


def test_enricher_handles_empty_trades(enricher, market):
    signal = DirectionalSignal(
        market=market, side="YES", confidence=0.6,
        indicators={}, suggested_size=10.0,
    )
    enriched = enricher.enrich(signal, [])
    assert enriched.confidence == signal.confidence
