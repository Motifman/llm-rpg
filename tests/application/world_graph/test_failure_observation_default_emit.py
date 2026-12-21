"""操作に失敗した出来事が、失敗の理由を持てることを保証する (#356)。"""

from __future__ import annotations

from ai_rpg_world.domain.world.value_object.spot_id import SpotId
from ai_rpg_world.domain.world_graph.event.spot_graph_event import (
    SpotObjectInteractionFailedEvent,
)
from ai_rpg_world.domain.world_graph.value_object.entity_id import EntityId
from ai_rpg_world.domain.world_graph.value_object.spot_graph_id import SpotGraphId
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId


class TestEventCarriesFailureReason:
    """`SpotObjectInteractionFailedEvent.failure_reason` を保持できる。"""

    def test_default_none(self) -> None:
        ev = SpotObjectInteractionFailedEvent.create(
            aggregate_id=SpotGraphId.create(1),
            aggregate_type="SpotGraphAggregate",
            entity_id=EntityId.create(1),
            spot_id=SpotId.create(1),
            object_id=SpotObjectId.create(1),
            action_name="open",
            observation_message="",
        )
        assert ev.failure_reason is None

    def test_event_included(self) -> None:
        """明示指定で event に乗る。"""
        ev = SpotObjectInteractionFailedEvent.create(
            aggregate_id=SpotGraphId.create(1),
            aggregate_type="SpotGraphAggregate",
            entity_id=EntityId.create(1),
            spot_id=SpotId.create(1),
            object_id=SpotObjectId.create(1),
            action_name="light_signal",
            observation_message="",
            failure_reason="火打ち石がなければ火を起こせない。",
        )
        assert ev.failure_reason == "火打ち石がなければ火を起こせない。"
