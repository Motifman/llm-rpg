"""落とす・拾う・渡すが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.world_graph.spot_graph_item_transfer_service import (
    SpotGraphItemTransferService,
)
from ai_rpg_world.domain.item.value_object.item_instance_id import ItemInstanceId
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.player.value_object.slot_id import SlotId

PLAYER_ID = PlayerId(1)
OTHER_PLAYER_ID = PlayerId(2)


def test_public_transfers_reject_missing_scope_before_repository_access() -> None:
    """確定区間未配線なら3つの公開更新入口はrepositoryへ触れず拒否する。"""
    graph = Mock()
    interiors = Mock()
    for method in (
        graph.find_graph,
        interiors.find_by_spot_id,
        interiors.save,
    ):
        method.side_effect = AssertionError("未配線時にrepositoryへ触れてはならない")
    service = SpotGraphItemTransferService(
        spot_graph_repository=graph,
        spot_interior_repository=interiors,
    )

    calls = (
        lambda: service.drop_item(PLAYER_ID, SlotId(0)),
        lambda: service.pickup_item(PLAYER_ID, ItemInstanceId.create(1)),
        lambda: service.give_item(PLAYER_ID, OTHER_PLAYER_ID, SlotId(0)),
    )
    for call in calls:
        with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
            call()

    for method in (
        graph.find_graph,
        interiors.find_by_spot_id,
        interiors.save,
    ):
        method.assert_not_called()
