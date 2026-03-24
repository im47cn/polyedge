# src/execution/executor.py
"""Submits orders to Polymarket CLOB and handles leg imbalance.

Uses a Write-Ahead Log pattern for crash safety: before submitting the
first arbitrage leg, the full intent is persisted to ``pending_arb_legs``.
On restart, any incomplete pairs are automatically recovered.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from src.execution.order_builder import OrderBuilder
from src.models import ArbitrageSignal, DirectionalSignal

logger = logging.getLogger(__name__)

MAX_RECOVERY_RETRIES = 3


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

    # ------------------------------------------------------------------
    # Crash recovery: complete any arbitrage pairs left unfinished
    # ------------------------------------------------------------------

    async def recover_pending_legs(self) -> int:
        """Attempt to complete arbitrage pairs interrupted by a crash.

        Returns the number of legs successfully recovered.
        """
        pending = await self._db.get_pending_arb_legs()
        if not pending:
            return 0

        logger.warning("Found %d pending arbitrage leg(s) to recover", len(pending))
        recovered = 0

        for leg in pending:
            arb_id = leg["arb_id"]
            retry = leg["retry_count"]

            if retry >= MAX_RECOVERY_RETRIES:
                logger.error("Pending leg %s exceeded max retries, marking failed", arb_id)
                await self._db.update_pending_arb_leg(arb_id, "failed")
                await self._notifier.critical(
                    f"Pending leg recovery FAILED after {retry} retries: "
                    f"{leg['pending_side']} on market {leg['market_id']}"
                )
                continue

            params = {
                "token_id": leg["pending_token_id"],
                "price": leg["pending_price"],
                "size": leg["pending_size"],
                "side": "BUY",
                "neg_risk": bool(leg["neg_risk"]),
            }

            try:
                logger.info("Recovering pending %s leg for arb %s (attempt %d)",
                            leg["pending_side"], arb_id, retry + 1)
                result = await self._client.post_order(params)
                filled = getattr(result, "filled_size", 0.0)

                if filled > 0:
                    await self._db.delete_pending_arb_leg(arb_id)
                    recovered += 1
                    logger.info("Recovered arb %s: %s filled %.1f",
                                arb_id, leg["pending_side"], filled)
                    await self._notifier.important(
                        f"Recovered pending {leg['pending_side']} leg: "
                        f"{filled:.1f} shares on market {leg['market_id']}"
                    )
                else:
                    # Order submitted but not filled — mark completed anyway
                    # (FAK order either fills or doesn't; no point retrying same price)
                    await self._db.update_pending_arb_leg(
                        arb_id, "unfilled", retry_count=retry + 1
                    )
                    logger.warning("Recovery order for %s not filled, will retry", arb_id)
                    await self._notifier.critical(
                        f"Pending leg {leg['pending_side']} NOT filled on recovery. "
                        f"Naked exposure: {leg['filled_side']} {leg['filled_size']:.1f} "
                        f"shares on market {leg['market_id']}"
                    )

            except Exception:
                logger.exception("Failed to recover pending leg %s", arb_id)
                await self._db.update_pending_arb_leg(
                    arb_id, "pending", retry_count=retry + 1
                )

        return recovered

    # ------------------------------------------------------------------
    # Arbitrage execution with Write-Ahead Log
    # ------------------------------------------------------------------

    async def execute_arbitrage(self, signal: ArbitrageSignal) -> dict[str, Any]:
        """Execute an arbitrage trade: submit YES and NO legs sequentially.

        Uses a Write-Ahead Log to ensure the NO leg can be recovered if the
        process crashes between the two submissions.
        """
        if self._paused:
            return {"error": "executor_paused"}

        yes_params, no_params = self._builder.build_arbitrage_pair(signal)
        arb_id = f"arb_{uuid.uuid4().hex[:8]}"

        # --- WAL: persist intent BEFORE submitting first leg ---
        await self._db.insert_pending_arb_leg(
            arb_id=arb_id,
            market_id=signal.market.condition_id,
            filled_side="YES",        # we submit YES first
            filled_size=0.0,          # not yet filled
            filled_price=yes_params["price"],
            pending_side="NO",
            pending_token_id=no_params["token_id"],
            pending_price=no_params["price"],
            pending_size=no_params["size"],
            neg_risk=signal.market.neg_risk,
        )

        # Submit YES leg
        yes_result = await self._client.post_order(yes_params)
        yes_filled = getattr(yes_result, "filled_size", 0.0)

        if yes_filled == 0:
            # YES didn't fill — no exposure, clean up WAL
            await self._db.delete_pending_arb_leg(arb_id)
            return {"yes_filled": 0.0, "no_filled": 0.0, "imbalance": 0.0}

        # YES filled — update WAL with actual fill before submitting NO
        await self._db.update_pending_arb_leg(arb_id, "yes_filled")

        # Submit NO leg
        no_result = await self._client.post_order(no_params)
        no_filled = getattr(no_result, "filled_size", 0.0)

        # Both legs attempted — clear WAL
        await self._db.delete_pending_arb_leg(arb_id)

        # Generate linked order IDs for order log
        yes_id = f"{arb_id}_y"
        no_id = f"{arb_id}_n"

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
