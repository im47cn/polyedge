"""Builds order parameters with tick alignment and negRisk handling."""

from __future__ import annotations

from decimal import Decimal

from src.models import ArbitrageSignal, DirectionalSignal


class OrderBuilder:
    @staticmethod
    def align_price(price: float, tick_size: float) -> float:
        d_price = Decimal(str(price))
        d_tick = Decimal(str(tick_size))
        return float(round(d_price / d_tick) * d_tick)

    def build_arbitrage_pair(self, signal: ArbitrageSignal) -> tuple[dict, dict]:
        market = signal.market
        yes_price = self.align_price(signal.yes_price, market.tick_size)
        no_price = self.align_price(signal.no_price, market.tick_size)
        common = {"size": signal.max_size, "side": "BUY", "neg_risk": market.neg_risk}
        yes_params = {**common, "token_id": market.yes_token_id, "price": yes_price}
        no_params = {**common, "token_id": market.no_token_id, "price": no_price}
        return yes_params, no_params

    def build_directional(self, signal: DirectionalSignal, size: float, price: float) -> dict:
        market = signal.market
        token_id = market.yes_token_id if signal.side == "YES" else market.no_token_id
        aligned_price = self.align_price(price, market.tick_size)
        return {
            "token_id": token_id, "price": aligned_price,
            "size": size, "side": "BUY", "neg_risk": market.neg_risk,
        }
