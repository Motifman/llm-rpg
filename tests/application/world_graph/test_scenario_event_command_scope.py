"""シナリオの出来事stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from ai_rpg_world.application.world_graph.spot_graph_scenario_event_stage_service import (
    SpotGraphScenarioEventStageService,
)
from ai_rpg_world.application.world_graph.world_flag_state import MutableWorldFlagState
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.item.value_object.item_spec_id import ItemSpecId
from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
    InteractionEffectTypeEnum,
)
from ai_rpg_world.domain.world_graph.value_object.connection_id import ConnectionId
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import InteractionEffect
from ai_rpg_world.domain.world_graph.value_object.scenario_event_def import ScenarioEventDef
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

OBJECT_ID = SpotObjectId.create(7)
CONNECTION_ID = ConnectionId.create(5)
REWARD_SPEC_ID = ItemSpecId(10)


def _event(event_id: str, *, full_effects: bool) -> ScenarioEventDef:
    effects: list[InteractionEffect] = [
        InteractionEffect(
            effect_type=InteractionEffectTypeEnum.SET_FLAG,
            parameters={"flag_name": f"{event_id}_flag"},
        )
    ]
    if full_effects:
        effects.extend(
            (
                InteractionEffect(
                    effect_type=InteractionEffectTypeEnum.CHANGE_OBJECT_STATE,
                    parameters={
                        "object_id": OBJECT_ID.value,
                        "state_updates": {"active": True},
                    },
                ),
                InteractionEffect(
                    effect_type=InteractionEffectTypeEnum.CHANGE_PASSAGE_STATE,
                    parameters={
                        "connection_id": CONNECTION_ID.value,
                        "new_state": "OPEN",
                    },
                ),
                InteractionEffect(
                    effect_type=InteractionEffectTypeEnum.GIVE_ITEM,
                    parameters={"item_spec_id": REWARD_SPEC_ID.value},
                ),
            )
        )
    effects.append(
        InteractionEffect(
            effect_type=InteractionEffectTypeEnum.SHOW_MESSAGE,
            parameters={"message": f"{event_id} committed"},
        )
    )
    return ScenarioEventDef(
        event_id=event_id,
        trigger="ON_TICK",
        once=True,
        conditions=(),
        effects=tuple(effects),
    )


def _unwired_stage(
    events: tuple[ScenarioEventDef, ...],
) -> tuple[
    SpotGraphScenarioEventStageService,
    MagicMock,
    MagicMock,
    MagicMock,
]:
    """未配線時の依存先接触を検査できるstageを返す。"""
    progress = MagicMock()
    graph_repository = MagicMock()
    evaluator = MagicMock()
    stage = SpotGraphScenarioEventStageService(
        scenario_events=events,
        spot_graph_repository=graph_repository,
        spot_interior_repository=MagicMock(),
        player_status_repository=MagicMock(),
        player_inventory_repository=MagicMock(),
        item_repository=MagicMock(),
        item_spec_repository=MagicMock(),
        world_flag_state=MutableWorldFlagState(),
        progress_store=progress,
        condition_evaluator=evaluator,
    )
    evaluator.reset_mock()
    progress.reset_mock()
    return stage, progress, graph_repository, evaluator


def test_missing_scope_rejects_before_reading_world_state() -> None:
    """event定義があれば確定区間未配線を進捗・graph評価より先に拒否する。"""
    stage, progress, graph_repository, evaluator = _unwired_stage((_event("alarm", full_effects=False),))

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        stage.run(WorldTick(1))

    assert progress.mock_calls == []
    assert graph_repository.mock_calls == []
    assert evaluator.mock_calls == []


def test_empty_event_definitions_are_a_noop_without_a_scope() -> None:
    """event定義が空なら確定区間未配線でも依存先へ触れず終了する。"""
    stage, progress, graph_repository, evaluator = _unwired_stage(())

    stage.run(WorldTick(1))

    assert progress.mock_calls == []
    assert graph_repository.mock_calls == []
    assert evaluator.mock_calls == []
