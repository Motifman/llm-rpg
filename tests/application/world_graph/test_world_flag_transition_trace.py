"""world flag の実変化だけが因果を保った trace になることを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.world_graph.world_flag_state import (
    MutableWorldFlagState,
    WorldFlagMutationContext,
    WorldFlagMutationSource,
)


class TestMutableWorldFlagStateTransitions:
    """集合の差分を、変わった flag ごとの状態遷移として通知する。"""

    def test_one_replacement_emits_one_transition_for_each_changed_flag(self) -> None:
        """一度の全体置換で二つ変われば、順序の安定した二件を通知する。"""
        state = MutableWorldFlagState()
        changes = []
        state.set_change_callback(changes.append)
        context = WorldFlagMutationContext(
            source=WorldFlagMutationSource.SCENARIO_EVENT,
            actor_player_id=None,
        )

        state.replace_from_interaction(
            frozenset({"task_weather", "lights_off"}),
            context=context,
        )

        assert [(change.flag_name, change.is_set, change.context) for change in changes] == [
            ("lights_off", True, context),
            ("task_weather", True, context),
        ]

    def test_reapplying_the_same_set_emits_no_duplicate_transition(self) -> None:
        """同じ集合の再設定は、既存 flag を変化として重ねて通知しない。"""
        state = MutableWorldFlagState()
        changes = []
        state.set_change_callback(changes.append)
        context = WorldFlagMutationContext(
            source=WorldFlagMutationSource.SCENARIO_EVENT,
            actor_player_id=None,
        )

        state.replace_from_interaction(frozenset({"task_weather"}), context=context)
        state.replace_from_interaction(frozenset({"task_weather"}), context=context)

        assert len(changes) == 1

    def test_removing_a_flag_emits_an_unset_transition(self) -> None:
        """既存 flag を降ろすと set=False の状態遷移を一件通知する。"""
        state = MutableWorldFlagState()
        changes = []
        state.set_change_callback(changes.append)
        context = WorldFlagMutationContext(
            source=WorldFlagMutationSource.PREPARED_ACTION,
            actor_player_id=3,
        )
        state.add("prepared:repair:3", context=context)
        changes.clear()

        state.remove("prepared:repair:3", context=context)

        assert [(change.flag_name, change.is_set, change.context) for change in changes] == [
            ("prepared:repair:3", False, context)
        ]

    def test_mutation_context_requires_an_explicit_actor(self) -> None:
        """actor が不明でも None を明記させ、呼び出し元の渡し忘れを許さない。"""
        with pytest.raises(TypeError):
            WorldFlagMutationContext(  # type: ignore[call-arg]
                source=WorldFlagMutationSource.SCENARIO_EVENT,
            )
