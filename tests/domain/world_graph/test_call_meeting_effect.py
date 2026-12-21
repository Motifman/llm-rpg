"""CALL_MEETING 効果を、ほかの効果と同じ操作に混ぜられないことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
    InteractionEffectTypeEnum,
)
from ai_rpg_world.domain.world_graph.exception.spot_graph_exception import (
    InteractionEffectValidationException,
)
from ai_rpg_world.domain.world_graph.value_object.interaction_def import InteractionDef
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import (
    InteractionEffect,
)


class TestCallMeetingEffect:
    """InteractionDef が、CALL_MEETING を単独の効果としてだけ受け付ける。"""

    def test_rejects_mixing_a_meeting_call_with_normal_effects(self) -> None:
        """会議開始と通常効果を同じinteractionへ直接構築しても拒否する。"""
        with pytest.raises(
            InteractionEffectValidationException,
            match="CALL_MEETING.*単独",
        ):
            InteractionDef(
                action_name="mixed_meeting",
                display_label="混在した会議",
                preconditions=(),
                effects=(
                    InteractionEffect(
                        effect_type=InteractionEffectTypeEnum.CALL_MEETING,
                        parameters={"trigger": "emergency_button"},
                    ),
                    InteractionEffect(
                        effect_type=InteractionEffectTypeEnum.SET_FLAG,
                        parameters={"flag_name": "must_not_be_set"},
                    ),
                ),
            )
