# src/price_stream.py
"""WebSocket connection to Polymarket CLOB for real-time order book data."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Callable

import websockets

from src.config import AppConfig
from src.models import Market

logger = logging.getLogger(__name__)

RECONNECT_BASE = 1.0
RECONNECT_MAX = 60.0


class OrderBook:
    """Local order book mirror for a single token."""

    def __init__(self):
        self.bids: list[tuple[float, float]] = []  # (price, size) sorted desc
        self.asks: list[tuple[float, float]] = []  # (price, size) sorted asc
        self.last_trade_price: float = 0.0
        self.updated_at: float = 0.0

    @property
    def best_bid(self) -> tuple[float, float] | None:
        return self.bids[0] if self.bids else None

    @property
    def best_ask(self) -> tuple[float, float] | None:
        return self.asks[0] if self.asks else None

    def update_from_snapshot(self, bids: list, asks: list) -> None:
        self.bids = sorted(
            [(float(b["price"]), float(b["size"])) for b in bids],
            key=lambda x: -x[0],
        )
        self.asks = sorted(
            [(float(a["price"]), float(a["size"])) for a in asks],
            key=lambda x: x[0],
        )
        self.updated_at = time.time()

    def apply_changes(self, changes: list) -> None:
        """Apply incremental price level changes."""
        for change in changes:
            side = change.get("side", "")
            price = float(change.get("price", 0))
            size = float(change.get("size", 0))

            if side == "BUY":
                self.bids = [(p, s) for p, s in self.bids if p != price]
                if size > 0:
                    self.bids.append((price, size))
                    self.bids.sort(key=lambda x: -x[0])
            elif side == "SELL":
                self.asks = [(p, s) for p, s in self.asks if p != price]
                if size > 0:
                    self.asks.append((price, size))
                    self.asks.sort(key=lambda x: x[0])

        self.updated_at = time.time()


class PriceStream:
    def __init__(self, config: AppConfig,
                 on_book_update: Callable[[str, OrderBook], None] | None = None):
        self._ws_url = config.polymarket.ws_url
        self._on_book_update = on_book_update
        self._books: dict[str, OrderBook] = {}  # token_id -> OrderBook
        self._subscribed_tokens: set[str] = set()
        self._ws = None
        self._running = False
        self._last_message_time: float = time.time()

    @property
    def last_message_time(self) -> float:
        return self._last_message_time

    def get_book(self, token_id: str) -> OrderBook | None:
        return self._books.get(token_id)

    def subscribe_market(self, market: Market) -> None:
        self._subscribed_tokens.add(market.yes_token_id)
        self._subscribed_tokens.add(market.no_token_id)
        self._books.setdefault(market.yes_token_id, OrderBook())
        self._books.setdefault(market.no_token_id, OrderBook())

    def unsubscribe_market(self, market: Market) -> None:
        self._subscribed_tokens.discard(market.yes_token_id)
        self._subscribed_tokens.discard(market.no_token_id)
        self._books.pop(market.yes_token_id, None)
        self._books.pop(market.no_token_id, None)

    async def run(self) -> None:
        self._running = True
        backoff = RECONNECT_BASE
        while self._running:
            try:
                await self._connect_and_listen()
                backoff = RECONNECT_BASE  # Reset on clean disconnect
            except Exception:
                logger.exception("WebSocket error, reconnecting in %.1fs", backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, RECONNECT_MAX)

    def stop(self) -> None:
        self._running = False

    async def close(self) -> None:
        self._running = False
        if self._ws:
            await self._ws.close()

    async def _connect_and_listen(self) -> None:
        async with websockets.connect(self._ws_url) as ws:
            self._ws = ws
            logger.info("WebSocket connected to %s", self._ws_url)

            # Subscribe
            if self._subscribed_tokens:
                sub_msg = json.dumps({
                    "assets_ids": list(self._subscribed_tokens),
                    "type": "market",
                })
                await ws.send(sub_msg)

            async for raw_msg in ws:
                if not self._running:
                    break
                self._last_message_time = time.time()
                try:
                    msg = json.loads(raw_msg)
                    self._handle_message(msg)
                except Exception:
                    logger.exception("Error processing WS message")

    def _handle_message(self, msg: dict) -> None:
        event_type = msg.get("event_type", "")
        asset_id = msg.get("asset_id", "")

        if not asset_id or asset_id not in self._books:
            return

        book = self._books[asset_id]

        if event_type == "book":
            bids = msg.get("bids", [])
            asks = msg.get("asks", [])
            book.update_from_snapshot(bids, asks)
        elif event_type == "last_trade_price":
            book.last_trade_price = float(msg.get("price", 0))
            book.updated_at = time.time()
        elif event_type == "price_change":
            changes = msg.get("changes", [])
            book.apply_changes(changes)
        elif event_type == "best_bid_ask":
            if "best_bid" in msg:
                bid = msg["best_bid"]
                price, size = float(bid["price"]), float(bid["size"])
                # Update top of book
                book.bids = [(p, s) for p, s in book.bids if p != price]
                if size > 0:
                    book.bids.insert(0, (price, size))
            if "best_ask" in msg:
                ask = msg["best_ask"]
                price, size = float(ask["price"]), float(ask["size"])
                book.asks = [(p, s) for p, s in book.asks if p != price]
                if size > 0:
                    book.asks.insert(0, (price, size))
            book.updated_at = time.time()

        if self._on_book_update:
            self._on_book_update(asset_id, book)
