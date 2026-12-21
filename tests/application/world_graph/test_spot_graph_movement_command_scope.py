"""移動の公開更新入口が、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.world_graph.spot_graph_movement_application_service import (
    SpotGraphMovementApplicationService,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.player.value_object.player_spot_navigation_state import (
    PlayerSpotNavigationState,
)
from ai_rpg_world.domain.world.value_object.spot_id import SpotId

_PLAYER_ID = PlayerId(1)
_FIRST = SpotId.create(1)
_SECOND = SpotId.create(2)


def test_public_mutations_reject_missing_command_scope_before_repository_access() -> None:
    """確定区間が未配線なら5つの公開更新入口はrepositoryへ触れず拒否する。"""
    graph_repository = Mock()
    status_repository = Mock()
    graph_repository.find_graph.side_effect = AssertionError("未配線時にgraphを読んではならない")
    status_repository.find_by_id.side_effect = AssertionError("未配線時にstatusを読んではならない")
    status_repository.save.side_effect = AssertionError("未配線時にstatusを保存してはならない")
    service = SpotGraphMovementApplicationService(
        graph_repository,
        status_repository,
    )
    calls = (
        lambda: service.move_to_sub_location(_PLAYER_ID, None),
        lambda: service.start_travel_to_spot(
            _PLAYER_ID,
            _SECOND,
            frozenset(),
            frozenset(),
        ),
        lambda: service.advance_spot_travel_one_tick(
            _PLAYER_ID,
            frozenset(),
            frozenset(),
        ),
        lambda: service.cancel_spot_travel(_PLAYER_ID),
        lambda: service.restore_spot_travel_state(
            _PLAYER_ID,
            PlayerSpotNavigationState.at_rest(_FIRST),
        ),
    )

    for call in calls:
        with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
            call()

    graph_repository.find_graph.assert_not_called()
    status_repository.find_by_id.assert_not_called()
    status_repository.save.assert_not_called()
