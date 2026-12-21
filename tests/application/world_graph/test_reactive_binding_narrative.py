"""状態の反応の宣言と、物の状態が変わった出来事が、書いた文 (narrative) を持てることを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.world_graph.event.spot_graph_event import (
    SpotObjectStateChangedEvent,
)
from ai_rpg_world.domain.world_graph.value_object.reactive_object_state_binding import (
    ReactiveObjectStateBinding,
)


class TestReactiveBindingNarrativeFields:
    """`ReactiveObjectStateBinding` が narrative を保持できる。"""

    def test_narrative(self) -> None:
        """両方向 narrative を保持できる。"""
        from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
            ScenarioEventCondition,
        )
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

        b = ReactiveObjectStateBinding(
            target_object_id=SpotObjectId.create(1),
            predicate=ScenarioEventCondition(condition_type="TICK_AT_LEAST", tick=100),
            on_true_state_updates=(("available", True),),
            on_false_state_updates=(("available", False),),
            narrative_on_true="ベリーがまた生っている",
            narrative_on_false=None,
        )
        assert b.narrative_on_true == "ベリーがまた生っている"
        assert b.narrative_on_false is None

    def test_narrative_unspecified_none_default(self) -> None:
        """narrative 未指定なら None default。"""
        from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
            ScenarioEventCondition,
        )
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import (
            SpotObjectId,
        )

        b = ReactiveObjectStateBinding(
            target_object_id=SpotObjectId.create(1),
            predicate=ScenarioEventCondition(
                condition_type="TICK_AT_LEAST",
                tick=100,
            ),
            on_true_state_updates=(("available", True),),
            on_false_state_updates=(),
        )
        assert b.narrative_on_true is None
        assert b.narrative_on_false is None


class TestSpotObjectStateChangedEventNarrativeField:
    """`SpotObjectStateChangedEvent` が narrative を保持できる。"""

    def test_narrative_default_none(self) -> None:
        from ai_rpg_world.domain.world.value_object.spot_id import SpotId
        from ai_rpg_world.domain.world_graph.value_object.spot_graph_id import SpotGraphId
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

        ev = SpotObjectStateChangedEvent.create(
            aggregate_id=SpotGraphId.create(1),
            aggregate_type="SpotGraphAggregate",
            spot_id=SpotId.create(1),
            object_id=SpotObjectId.create(1),
            old_state={"a": False},
            new_state={"a": True},
        )
        assert ev.narrative is None

    def test_narrative_event_included(self) -> None:
        """narrative 明示指定で event に乗る。"""
        from ai_rpg_world.domain.world.value_object.spot_id import SpotId
        from ai_rpg_world.domain.world_graph.value_object.spot_graph_id import SpotGraphId
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

        ev = SpotObjectStateChangedEvent.create(
            aggregate_id=SpotGraphId.create(1),
            aggregate_type="SpotGraphAggregate",
            spot_id=SpotId.create(1),
            object_id=SpotObjectId.create(1),
            old_state={"a": False},
            new_state={"a": True},
            narrative="花が咲いた",
        )
        assert ev.narrative == "花が咲いた"
