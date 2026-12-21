from datetime import datetime
from unittest.mock import Mock

import pytest

from ai_rpg_world.application.trade.handlers.trade_event_handler import TradeEventHandler
from ai_rpg_world.domain.item.enum.item_enum import ItemType, Rarity
from ai_rpg_world.domain.item.value_object.item_instance_id import ItemInstanceId
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.trade.event.trade_event import (
    TradeAcceptedEvent,
    TradeCancelledEvent,
    TradeDeclinedEvent,
    TradeOfferedEvent,
)
from ai_rpg_world.domain.trade.value_object.trade_id import TradeId
from ai_rpg_world.domain.trade.value_object.trade_listing_projection import TradeListingProjection
from ai_rpg_world.domain.trade.value_object.trade_requested_gold import TradeRequestedGold
from ai_rpg_world.domain.trade.value_object.trade_scope import TradeScope

_TS = datetime(2024, 1, 1, 12, 0, 0)


def _listing(seller_name: str = "Seller") -> TradeListingProjection:
    return TradeListingProjection(
        seller_display_name=seller_name,
        item_name="Test Item",
        item_quantity=1,
        item_type=ItemType.CONSUMABLE,
        item_rarity=Rarity.COMMON,
        item_description="Test Desc",
        item_equipment_type=None,
        durability_current=None,
        durability_max=None,
    )


class TestTradeEventHandler:
    @pytest.mark.parametrize(
        ("method_name", "consumer_id"),
        (
            ("handle_trade_offered", TradeEventHandler.OFFERED_CONSUMER_ID),
            ("handle_trade_accepted", TradeEventHandler.ACCEPTED_CONSUMER_ID),
            ("handle_trade_cancelled", TradeEventHandler.CANCELLED_CONSUMER_ID),
            ("handle_trade_declined", TradeEventHandler.DECLINED_CONSUMER_ID),
        ),
    )
    def test_each_handler_uses_stable_consumer_id(
        self,
        method_name: str,
        consumer_id: str,
    ) -> None:
        """4種のhandlerは種類ごとに安定したconsumer IDをexecutorへ渡す。"""
        executor = Mock()
        executor.execute_once.return_value = False
        handler = TradeEventHandler(executor)
        common = {
            "event_id": 123,
            "occurred_at": _TS,
            "aggregate_id": TradeId(999003),
            "aggregate_type": "TradeAggregate",
        }
        events = {
            "handle_trade_offered": TradeOfferedEvent(
                **common,
                seller_id=PlayerId(1),
                offered_item_id=ItemInstanceId(100),
                requested_gold=TradeRequestedGold.of(500),
                trade_scope=TradeScope.global_trade(),
                listing_projection=_listing(),
                trade_created_at=_TS,
            ),
            "handle_trade_accepted": TradeAcceptedEvent(
                **common,
                buyer_id=PlayerId(2),
                buyer_display_name="Buyer",
                listing_projection=_listing(),
                seller_id=PlayerId(1),
                offered_item_id=ItemInstanceId(100),
                requested_gold=TradeRequestedGold.of(500),
                trade_created_at=_TS,
            ),
            "handle_trade_cancelled": TradeCancelledEvent(**common),
            "handle_trade_declined": TradeDeclinedEvent(
                **common,
                decliner_id=PlayerId(2),
            ),
        }

        getattr(handler, method_name)(events[method_name])

        assert executor.execute_once.call_args.kwargs["consumer_id"] == consumer_id
        assert executor.execute_once.call_args.kwargs["event_id"] == 123
