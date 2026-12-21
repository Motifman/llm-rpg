"""同時操作のstageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.world_graph.synchronized_action_resolver_stage_service import (
    SynchronizedActionResolverStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
    InteractionEffectTypeEnum,
)
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import (
    InteractionEffect,
)
from ai_rpg_world.domain.world_graph.value_object.synchronized_action_group import (
    SynchronizedActionGroup,
)


def _effect(effect_type: InteractionEffectTypeEnum, **parameters) -> InteractionEffect:
    return InteractionEffect(effect_type=effect_type, parameters=parameters)


def _group(
    group_id: str,
    action_names: tuple[str, str],
    *,
    connection_id: int,
) -> SynchronizedActionGroup:
    return SynchronizedActionGroup(
        group_id=group_id,
        required_action_names=action_names,
        window_ticks=2,
        on_complete=(
            _effect(
                InteractionEffectTypeEnum.CHANGE_PASSAGE_STATE,
                connection_id=connection_id,
                new_state="OPEN",
            ),
            _effect(
                InteractionEffectTypeEnum.SET_FLAG,
                flag_name=f"{group_id}_done",
            ),
            _effect(
                InteractionEffectTypeEnum.SHOW_MESSAGE,
                message=f"{group_id} completed",
            ),
        ),
    )


def test_groups_require_scope_before_registry_access() -> None:
    """groupがある公開runはregistryへ触れる前にscope未配線を拒否する。"""
    registry = Mock()
    flags = Mock()
    registry.find_oldest_for_action.side_effect = AssertionError("scope確認前にregistryへ触れてはいけない")
    flags.as_frozen_set.side_effect = AssertionError("scope確認前にworld flagへ触れてはいけない")
    stage = SynchronizedActionResolverStageService(
        groups=(_group("alpha", ("left", "right"), connection_id=10),),
        registry=registry,
        world_flag_state=flags,
    )

    with pytest.raises(RuntimeError, match="synchronized action.*未配線"):
        stage.run(WorldTick(5))

    registry.find_oldest_for_action.assert_not_called()
    flags.as_frozen_set.assert_not_called()


def test_empty_groups_are_noop_without_scope() -> None:
    """groupが空ならscope・registry・world flagを使わず終了する。"""
    registry = Mock()
    flags = Mock()
    stage = SynchronizedActionResolverStageService(
        groups=(),
        registry=registry,
        world_flag_state=flags,
    )

    stage.run(WorldTick(5))

    registry.find_oldest_for_action.assert_not_called()
    flags.as_frozen_set.assert_not_called()
