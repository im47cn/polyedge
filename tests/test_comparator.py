# tests/test_comparator.py
import pytest

from src.benchmark.comparator import PerformanceComparator


def test_compute_snapshot():
    comp = PerformanceComparator()
    my_trades = [
        {"realized_pnl": 5.0, "size": 50, "price": 0.35},
        {"realized_pnl": -2.0, "size": 30, "price": 0.60},
        {"realized_pnl": 3.0, "size": 20, "price": 0.40},
    ]
    oat_trades = [
        {"realized_pnl": 4.0, "size": 80, "price": 0.65},
        {"realized_pnl": -1.0, "size": 20, "price": 0.30},
    ]
    snap = comp.compute("1h", my_trades, oat_trades)
    assert snap.my_pnl == pytest.approx(6.0)
    assert snap.my_trades == 3
    assert snap.my_win_rate == pytest.approx(2 / 3)
    assert snap.oat_pnl == pytest.approx(3.0)
    assert snap.pnl_delta == pytest.approx(3.0)


def test_compute_with_no_trades():
    comp = PerformanceComparator()
    snap = comp.compute("1h", [], [])
    assert snap.my_pnl == 0.0
    assert snap.my_win_rate == 0.0
    assert snap.alpha == 0.0
