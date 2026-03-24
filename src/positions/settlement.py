# src/positions/settlement.py
"""Settlement P&L calculation and redemption handling."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def calculate_settlement_pnl(
    side: str, size: float, avg_entry: float, outcome: str
) -> float:
    """Calculate realized P&L when a market settles.

    Args:
        side: "YES" or "NO" - which token we hold
        size: number of shares
        avg_entry: average purchase price per share
        outcome: "YES" or "NO" - the winning outcome

    Returns:
        Realized P&L in USDC
    """
    if side == outcome:
        # We hold winning shares - redeem at $1.00 each
        return (1.0 - avg_entry) * size
    else:
        # We hold losing shares - worth $0
        return -avg_entry * size
