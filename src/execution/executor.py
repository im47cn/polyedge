# src/execution/executor.py
"""Submits orders to Polymarket CLOB and handles leg imbalance."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from src.execution.order_builder import OrderBuilder
from src.models import ArbitrageSignal, DirectionalSignal

logger = logging.getLogger(__name__)


class OrderExecutor:
    def __init__(self, client, builder: OrderBuilder, db, notifier):
        self._client = client
        self._builder = builder
        self._db = db
        self._notifier = notifier
        self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True
        logger.warning("Order executor PAUSED")

    def resume(self) -> None:
        self._paused = False
        logger.info("Order executor RESUMED")

    async def execute_arbitrage(self, signal: ArbitrageSignal) -> dict[str, Any]:
        """Execute an arbitrage trade: submit YES and NO legs sequentially."""
        if self._paused:
            return {"error": "executor_paused"}

        yes_params, no_params = self._builder.build_arbitrage_pair(signal)

        # Generate linked order IDs
        yes_id = f"arb_y_{uuid.uuid4().hex[:8]}"
        no_id = f"arb_n_{uuid.uuid4().hex[:8]}"

        # Submit YES leg
        yes_result = await self._client.post_order(yes_params)
        yes_filled = getattr(yes_result, "filled_size", 0.0)

        # Submit NO leg
        no_result = await self._client.post_order(no_params)
        no_filled = getattr(no_result, "filled_size", 0.0)

        # Log to DB
        await self._db.insert_order(
            order_id=yes_id, market_id=signal.market.condition_id,
            side="YES", direction="BUY", price=yes_params["price"],
            size=yes_params["size"], order_type="FAK",
            strategy="arbitrage", linked_order_id=no_id,
        )
        await self._db.insert_order(
            order_id=no_id, market_id=signal.market.condition_id,
            side="NO", direction="BUY", price=no_params["price"],
            size=no_params["size"], order_type="FAK",
            strategy="arbitrage", linked_order_id=yes_id,
        )

        imbalance = abs(yes_filled - no_filled)
        result = {
            "yes_filled": yes_filled,
            "no_filled": no_filled,
            "imbalance": imbalance,
        }

        # Handle single-leg exposure
        if (yes_filled > 0 and no_filled == 0) or (no_filled > 0 and yes_filled == 0):
            exposed_side = "YES" if yes_filled > 0 else "NO"
            exposed_size = max(yes_filled, no_filled)
            await self._notifier.critical(
                f"Single-leg exposure: {exposed_side} {exposed_size} shares "
                f"on {signal.market.question}"
            )
            logger.error("Single-leg exposure on %s", signal.market.condition_id)

        elif imbalance > 0 and imbalance / max(yes_filled, no_filled, 1) > 0.1:
            logger.warning("Leg imbalance %.1f on %s",
                           imbalance, signal.market.condition_id)

        return result

    async def execute_directional(self, signal: DirectionalSignal,
                                  size: float, price: float) -> dict[str, Any]:
        """Execute a directional trade."""
        if self._paused:
            return {"error": "executor_paused"}

        params = self._builder.build_directional(signal, size, price)
        result = await self._client.post_order(params)
        filled = getattr(result, "filled_size", 0.0)

        order_id = f"dir_{uuid.uuid4().hex[:8]}"
        await self._db.insert_order(
            order_id=order_id, market_id=signal.market.condition_id,
            side=signal.side, direction="BUY", price=params["price"],
            size=size, order_type="GTC", strategy="directional",
        )

        return {"filled": filled, "order_id": order_id}

    async def cancel_all(self) -> None:
        """Cancel all open orders."""
        try:
            await self._client.cancel_all()
            logger.info("All open orders cancelled")
        except Exception:
            logger.exception("Failed to cancel all orders")
