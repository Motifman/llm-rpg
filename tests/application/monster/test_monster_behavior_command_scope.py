"""monster行動tickが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.monster.services.spot_monster_behavior_tick_service import (
    SpotMonsterBehaviorTickService,
)
from ai_rpg_world.domain.common.value_object import WorldTick


def test_tick_without_scope_fails_before_repository_access() -> None:
    """scope未配線の公開tickはrepositoryやorchestratorに触れず拒否する。"""
    graph = Mock()
    monsters = Mock()
    players = Mock()
    orchestrator = Mock()
    graph.find_graph.side_effect = AssertionError("graph must not be read")
    monsters.find_by_id.side_effect = AssertionError("monster must not be read")
    players.find_by_id.side_effect = AssertionError("player must not be read")

    service = SpotMonsterBehaviorTickService(
        graph,
        monsters,
        players,
        orchestrator,
    )

    with pytest.raises(
        RuntimeError,
        match="monster behavior用CommandScopeFactoryが未配線",
    ):
        service.tick(WorldTick(1))

    graph.find_graph.assert_not_called()
    monsters.find_by_id.assert_not_called()
    players.find_by_id.assert_not_called()
    orchestrator.execute_monster_attack.assert_not_called()
