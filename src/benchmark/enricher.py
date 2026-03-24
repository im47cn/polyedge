# src/benchmark/enricher.py
"""Enriches directional signals with Uncommon-Oat's trading bias."""

from __future__ import annotations

from dataclasses import replace

from src.models import DirectionalSignal

# Map Polymarket "Up"/"Down" to "YES"/"NO"
_SIDE_MAP = {"Up": "YES", "Down": "NO", "YES": "YES", "NO": "NO"}


class SignalEnricher:
    def __init__(self, oat_weight: float = 0.3):
        self._weight = oat_weight

    def enrich(
        self, signal: DirectionalSignal, oat_trades: list[dict]
    ) -> DirectionalSignal:
        if not oat_trades:
            return signal

        # Calculate Oat's directional bias for this market
        yes_volume = 0.0
        no_volume = 0.0
        for t in oat_trades:
            mapped = _SIDE_MAP.get(t.get("side", ""), "")
            size = t.get("size", 0)
            if mapped == "YES":
                yes_volume += size
            elif mapped == "NO":
                no_volume += size

        total = yes_volume + no_volume
        if total == 0:
            return signal

        oat_side = "YES" if yes_volume > no_volume else "NO"
        bias_strength = abs(yes_volume - no_volume) / total  # 0-1

        if oat_side != signal.side:
            return signal  # Misaligned, no boost

        boosted_confidence = signal.confidence * (1.0 + bias_strength * self._weight)
        boosted_confidence = min(boosted_confidence, 1.0)

        new_indicators = {**signal.indicators, "oat_alignment": bias_strength}
        return replace(signal, confidence=boosted_confidence, indicators=new_indicators)
