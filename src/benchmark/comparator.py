# src/benchmark/comparator.py
"""Compares our trading performance against Uncommon-Oat."""

from __future__ import annotations

from datetime import datetime, timezone

from src.models import PerformanceSnapshot


class PerformanceComparator:
    def compute(
        self,
        period: str,
        my_trades: list[dict],
        oat_trades: list[dict],
    ) -> PerformanceSnapshot:
        my_pnl = sum(t.get("realized_pnl", 0) for t in my_trades)
        my_volume = sum(t.get("size", 0) * t.get("price", 0) for t in my_trades)
        my_wins = sum(1 for t in my_trades if t.get("realized_pnl", 0) > 0)
        my_count = len(my_trades)
        my_wr = my_wins / my_count if my_count > 0 else 0.0

        oat_pnl = sum(t.get("realized_pnl", 0) for t in oat_trades)
        oat_volume = sum(t.get("size", 0) * t.get("price", 0) for t in oat_trades)
        oat_wins = sum(1 for t in oat_trades if t.get("realized_pnl", 0) > 0)
        oat_count = len(oat_trades)
        oat_wr = oat_wins / oat_count if oat_count > 0 else 0.0

        delta = my_pnl - oat_pnl
        alpha = delta / max(oat_volume, 1.0) if oat_volume > 0 else 0.0

        return PerformanceSnapshot(
            period=period,
            timestamp=datetime.now(timezone.utc),
            my_pnl=my_pnl,
            my_volume=my_volume,
            my_trades=my_count,
            my_win_rate=my_wr,
            oat_pnl=oat_pnl,
            oat_volume=oat_volume,
            oat_trades=oat_count,
            oat_win_rate=oat_wr,
            pnl_delta=delta,
            alpha=alpha,
        )
