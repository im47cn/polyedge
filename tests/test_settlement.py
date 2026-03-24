# tests/test_settlement.py
import pytest
from datetime import datetime, timezone

from src.positions.settlement import calculate_settlement_pnl


def test_settlement_pnl_yes_wins():
    """YES outcome wins, we hold YES shares."""
    pnl = calculate_settlement_pnl(side="YES", size=100, avg_entry=0.35, outcome="YES")
    assert pnl == pytest.approx(65.0)


def test_settlement_pnl_yes_loses():
    """NO outcome wins, we hold YES shares -> total loss."""
    pnl = calculate_settlement_pnl(side="YES", size=100, avg_entry=0.35, outcome="NO")
    assert pnl == pytest.approx(-35.0)


def test_settlement_pnl_arbitrage_pair():
    """Arbitrage: hold both YES and NO, one wins."""
    yes_pnl = calculate_settlement_pnl("YES", 50, 0.35, "YES")
    no_pnl = calculate_settlement_pnl("NO", 50, 0.63, "YES")
    total = yes_pnl + no_pnl
    assert total == pytest.approx(1.0)
