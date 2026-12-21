"""TrapDef が、欠けた宣言を断り、作ったあとに変わらないことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import InteractionEffectTypeEnum
from ai_rpg_world.domain.world_graph.enum.trap_trigger_type import TrapTriggerTypeEnum
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import InteractionEffect
from ai_rpg_world.domain.world_graph.value_object.trap_def import TrapDef


def _damage_effect(damage: int = 10) -> InteractionEffect:
    return InteractionEffect(
        effect_type=InteractionEffectTypeEnum.APPLY_DAMAGE,
        parameters={"damage": damage, "message": "罠が発動した！"},
    )


def _entry_trap(
    trap_id: str = "spike_trap",
    is_repeating: bool = False,
    is_hidden: bool = True,
    disarm_conditions: tuple = (),
    effects: tuple | None = None,
) -> TrapDef:
    return TrapDef(
        trap_id=trap_id,
        trigger_type=TrapTriggerTypeEnum.ON_ENTRY,
        effects=effects or (_damage_effect(),),
        is_hidden=is_hidden,
        is_repeating=is_repeating,
        disarm_conditions=disarm_conditions,
    )


class TestTrapDefValidation:
    """TrapDef のバリデーション・イミュータブル性テスト"""

    def test_trap_def_is_frozen(self) -> None:
        """TrapDefがfrozenであること"""
        trap = _entry_trap()
        with pytest.raises(AttributeError):
            trap.trap_id = "changed"  # type: ignore[misc]

    def test_empty_trap_id_raises(self) -> None:
        """空のtrap_idでValueErrorが発生すること"""
        with pytest.raises(ValueError, match="trap_id cannot be empty"):
            TrapDef(
                trap_id="",
                trigger_type=TrapTriggerTypeEnum.ON_ENTRY,
                effects=(_damage_effect(),),
            )

    def test_no_effects_raises(self) -> None:
        """効果なしのTrapDefでValueErrorが発生すること"""
        with pytest.raises(ValueError, match="must have at least one effect"):
            TrapDef(
                trap_id="empty",
                trigger_type=TrapTriggerTypeEnum.ON_ENTRY,
                effects=(),
            )
