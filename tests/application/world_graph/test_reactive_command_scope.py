"""物の反応stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.world_graph.reactive_object_state_binding_stage_service import (
    ReactiveObjectStateBindingStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.world_graph.value_object.connection_id import ConnectionId
from ai_rpg_world.domain.world_graph.value_object.reactive_object_state_binding import (
    ReactiveObjectStateBinding,
)
from ai_rpg_world.domain.world_graph.value_object.reactive_passage_binding import (
    ReactivePassageBinding,
)
from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
    ScenarioEventCondition,
)
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

OBJECT_ID = SpotObjectId.create(7)


def test_object_binding_requires_scope_before_condition_evaluation() -> None:
    """bindingがある公開runは条件評価へ触れる前にscope未配線を拒否する。"""
    evaluator = Mock()
    evaluator.evaluate_diagnostic.side_effect = AssertionError("scope確認前に条件評価へ触れてはいけない")
    stage = ReactiveObjectStateBindingStageService(
        bindings=(_probability_binding(key="power"),),
        condition_evaluator=evaluator,
    )
    evaluator.reset_mock()

    with pytest.raises(RuntimeError, match="reactive object.*未配線"):
        stage.run(WorldTick(1))

    evaluator.evaluate_diagnostic.assert_not_called()


def test_object_binding_with_no_bindings_is_noop_without_scope() -> None:
    """bindingが空ならscopeも条件評価も使わず副作用なしで終了する。"""
    evaluator = Mock()
    stage = ReactiveObjectStateBindingStageService(
        bindings=(),
        condition_evaluator=evaluator,
    )
    evaluator.reset_mock()

    stage.run(WorldTick(1))

    evaluator.evaluate_diagnostic.assert_not_called()


def _probability_binding(
    *, key: str, connection_id: int | None = None
) -> ReactiveObjectStateBinding | ReactivePassageBinding:
    predicate = ScenarioEventCondition(
        condition_type="PROBABILITY",
        probability=1.0,
    )
    if connection_id is not None:
        return ReactivePassageBinding(
            target_connection_id=ConnectionId.create(connection_id),
            predicate=predicate,
            on_true_state="OPEN",
            on_false_state="LOCKED",
        )
    return ReactiveObjectStateBinding(
        target_object_id=OBJECT_ID,
        predicate=predicate,
        on_true_state_updates=((key, True),),
        on_false_state_updates=((key, False),),
    )
