"""商人との売買が、確定区間が未配線のときに、依存先へ触れる前に断ることを保証する。"""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.world_graph.spot_graph_merchant_trade_service import (
    SpotGraphMerchantTradeService,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId


def _untouchable_dependency(name: str) -> Mock:
    dependency = Mock(name=name)
    dependency.configure_mock(
        **{
            method: Mock(side_effect=AssertionError(f"{name}.{method} was touched"))
            for method in (
                "board",
                "find_graph",
                "find_by_id",
                "find_by_name",
                "find_by_spec_id",
                "find_all",
                "list_all",
                "list_for_target",
                "has_offer_between",
                "next_offer_id",
                "put",
                "save",
                "publish_all",
            )
        }
    )
    return dependency


def _merchant_trade() -> tuple[SpotGraphMerchantTradeService, tuple[Mock, ...]]:
    dependencies = tuple(
        _untouchable_dependency(name)
        for name in (
            "graph",
            "statuses",
            "inventories",
            "items",
            "item_specs",
            "freeze",
            "events",
        )
    )
    service = SpotGraphMerchantTradeService(
        spot_graph_repository=dependencies[0],
        player_status_repository=dependencies[1],
        player_inventory_repository=dependencies[2],
        item_repository=dependencies[3],
        item_spec_repository=dependencies[4],
        trade_freeze_service=dependencies[5],
        event_publisher=dependencies[6],
    )
    return service, dependencies


@pytest.mark.parametrize("method", ("buy", "sell"))
def test_merchant_trade_updates_require_command_scope_before_dependencies(
    method: str,
) -> None:
    """商人との購入・売却はscope未配線なら状態やpublisherへ触れる前に拒否する。"""
    service, dependencies = _merchant_trade()

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        getattr(service, method)(PlayerId(1), merchant_id=1, item_spec_id=1, quantity=1)

    assert all(dependency.mock_calls == [] for dependency in dependencies)
