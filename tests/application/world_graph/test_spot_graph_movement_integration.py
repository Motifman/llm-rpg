from __future__ import annotations

from dataclasses import dataclass

import pytest
from tests.support.player_status_examples import create_test_status_aggregate

from ai_rpg_world.application.world_graph.spot_graph_travel_stage_service import (
    SpotGraphTravelStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.item.value_object.item_spec_id import ItemSpecId
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.player.value_object.player_spot_navigation_state import (
    PlayerSpotNavigationState,
)
from ai_rpg_world.domain.world.value_object.spot_id import SpotId
from ai_rpg_world.domain.world_graph.value_object.connection_id import ConnectionId
from ai_rpg_world.infrastructure.repository.in_memory_player_status_repository import (
    InMemoryPlayerStatusRepository,
)


@dataclass
class _FixedContext:
    items: frozenset[ItemSpecId]
    flags: frozenset[str]

    def owned_item_spec_ids_for(self, player_id: PlayerId) -> frozenset[ItemSpecId]:
        del player_id
        return self.items

    def world_flags(self) -> frozenset[str]:
        return self.flags


def test_first_arrival_callback_survives_a_later_player_failure() -> None:
    """先のplayerの確定済み到着は後続playerの失敗で失われない。"""
    player_repo = InMemoryPlayerStatusRepository()
    first = create_test_status_aggregate(player_id=1)
    first.set_spot_navigation_state(
        PlayerSpotNavigationState.begin_travel(
            route=(SpotId.create(1), SpotId.create(2)),
            leg_connection_ids=(ConnectionId.create(1),),
            leg_travel_ticks=(1,),
        )
    )
    second = create_test_status_aggregate(player_id=2)
    second.set_spot_navigation_state(
        PlayerSpotNavigationState.begin_travel(
            route=(SpotId.create(1), SpotId.create(2)),
            leg_connection_ids=(ConnectionId.create(1),),
            leg_travel_ticks=(1,),
        )
    )
    player_repo.save(first)
    player_repo.save(second)

    class _Movement:
        def cancel_spot_travel(self, player_id: PlayerId) -> None:
            raise AssertionError(f"unexpected cancellation: {player_id}")

        def advance_spot_travel_one_tick(self, player_id, items, flags) -> None:
            del items, flags
            if player_id == PlayerId(2):
                raise RuntimeError("second player failed")
            status = player_repo.find_by_id(player_id)
            assert status is not None
            status.set_spot_navigation_state(PlayerSpotNavigationState.at_rest(SpotId.create(2)))
            player_repo.save(status)

    arrived: list[int] = []
    committed: list[int] = []
    stage = SpotGraphTravelStageService(
        player_repo,
        _Movement(),  # type: ignore[arg-type]
        _FixedContext(items=frozenset(), flags=frozenset()),
        on_arrival=lambda player_id: arrived.append(int(player_id)),
        on_travel_tick_committed=lambda player_id: committed.append(int(player_id)),
    )

    with pytest.raises(RuntimeError, match="second player failed"):
        stage.run(WorldTick(1))

    assert arrived == [1]
    assert committed == [1]
