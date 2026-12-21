"""通路の反応stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from ai_rpg_world.application.world_graph.reactive_passage_binding_stage_service import (
    ReactivePassageBindingStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.world_graph.value_object.connection_id import ConnectionId
from ai_rpg_world.domain.world_graph.value_object.reactive_passage_binding import (
    ReactivePassageBinding,
)
from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
    ScenarioEventCondition,
)


def _player_at_control_room_binding() -> ReactivePassageBinding:
    return ReactivePassageBinding(
        target_connection_id=ConnectionId.create(10),
        predicate=ScenarioEventCondition(
            condition_type="PLAYER_AT_SPOT",
            spot_id=1,
        ),
        on_true_state="OPEN",
        on_false_state="LOCKED",
    )


def _unwired_stage(
    bindings: tuple[ReactivePassageBinding, ...],
) -> tuple[ReactivePassageBindingStageService, MagicMock, MagicMock]:
    """未配線時のrepository・評価器接触を検査できるstageを返す。"""
    graph_repository = MagicMock()
    evaluator = MagicMock()
    stage = ReactivePassageBindingStageService(
        bindings=bindings,
        spot_graph_repository=graph_repository,
        condition_evaluator=evaluator,
    )
    graph_repository.reset_mock()
    evaluator.reset_mock()
    return stage, graph_repository, evaluator


def test_missing_scope_rejects_before_reading_or_evaluating() -> None:
    """bindingがあれば未配線をgraph参照・条件評価より先に拒否する。"""
    stage, graph_repository, evaluator = _unwired_stage((_player_at_control_room_binding(),))

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        stage.run(WorldTick(1))

    assert graph_repository.mock_calls == []
    assert evaluator.mock_calls == []


def test_empty_bindings_are_a_noop_without_a_scope() -> None:
    """bindingが空なら確定区間未配線でも依存先へ触れず終了する。"""
    stage, graph_repository, evaluator = _unwired_stage(())

    stage.run(WorldTick(1))

    assert graph_repository.mock_calls == []
    assert evaluator.mock_calls == []
