"""失敗の理由がイベントに乗ることと、同じ失敗の連発を ``dedup_window`` の間は出さないことを保証する (#356)。"""

from __future__ import annotations

from unittest.mock import MagicMock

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


class TestServiceDedupThrottle:
    """`SpotInteractionApplicationService` の dedup throttle 動作。"""

    def _make_service(self, dedup_window: int = 24):
        from ai_rpg_world.application.world_graph.spot_interaction_application_service import (
            SpotInteractionApplicationService,
        )
        from ai_rpg_world.application.world_graph.world_flag_state import (
            MutableWorldFlagState,
        )

        service = SpotInteractionApplicationService(
            spot_graph_repository=MagicMock(),
            spot_interior_repository=MagicMock(),
            player_inventory_repository=MagicMock(),
            item_repository=MagicMock(),
            item_spec_repository=MagicMock(),
            world_flag_state=MutableWorldFlagState(),
            event_publisher=MagicMock(),
            failure_observation_dedup_window=dedup_window,
        )
        return service

    def _emit(self, service, *, tick: int, reason: str = "火打ち石が無い"):
        """直接 _maybe_emit_failure_observation を呼んで挙動を検証する。"""
        from ai_rpg_world.domain.common.value_object import WorldTick
        from ai_rpg_world.domain.world_graph.entity.spot_interior import SpotInterior
        from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
        from ai_rpg_world.domain.world_graph.enum.spot_object_type import (
            SpotObjectTypeEnum,
        )

        obj_id = SpotObjectId.create(100)
        # idef は無い (= override 無し) シンプル interior を作る
        obj = SpotObject(
            object_id=obj_id,
            name="狼煙台",
            description="石組み",
            object_type=SpotObjectTypeEnum.OTHER,
            state={},
            interactions=(),
            is_visible=True,
        )
        interior = SpotInterior(
            sub_locations=(),
            objects=(obj,),
            ground_items=(),
            discoverable_items=(),
        )
        graph = MagicMock()
        graph.graph_id = SpotGraphId.create(1)
        service._maybe_emit_failure_observation(
            interior=interior,
            object_id=obj_id,
            action_name="light_signal",
            entity_id=EntityId.create(1),
            spot_id=SpotId.create(1),
            graph=graph,
            failure_reason=reason,
            current_tick=WorldTick(tick),
        )
        return service._event_publisher.publish_all.call_count

    def test_first_emit(self) -> None:
        """初回 emit される。"""
        service = self._make_service()
        assert self._emit(service, tick=10) == 1

    def test_dedup_window_two_skip(self) -> None:
        """dedup window 内 2回目は skip。"""
        service = self._make_service(dedup_window=24)
        assert self._emit(service, tick=10) == 1
        # tick 10 + 5 = window 24 以内 → skip
        assert self._emit(service, tick=15) == 1

    def test_dedup_window_exceeds_emit(self) -> None:
        """dedup window 超過なら 再度 emit。"""
        service = self._make_service(dedup_window=24)
        assert self._emit(service, tick=10) == 1
        # tick 10 + 24 = ちょうど window 境界 → 再 emit
        assert self._emit(service, tick=34) == 2

    def test_different_reason_independently_dedup(self) -> None:
        """別 reason は独立に dedup。"""
        service = self._make_service(dedup_window=24)
        assert self._emit(service, tick=10, reason="火打ち石が無い") == 1
        # 別 reason は別 key → 同 tick でも emit される
        assert self._emit(service, tick=12, reason="流木が足りない") == 2

    def test_current_tick_none_dedup_skip(self) -> None:
        """tick 不明の呼び出しでは dedup を無効化する (legacy 互換)。"""
        service = self._make_service()
        from ai_rpg_world.domain.world_graph.entity.spot_interior import SpotInterior
        from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
        from ai_rpg_world.domain.world_graph.enum.spot_object_type import (
            SpotObjectTypeEnum,
        )

        obj_id = SpotObjectId.create(100)
        obj = SpotObject(
            object_id=obj_id,
            name="狼煙台",
            description="d",
            object_type=SpotObjectTypeEnum.OTHER,
            state={},
            interactions=(),
            is_visible=True,
        )
        interior = SpotInterior(
            sub_locations=(),
            objects=(obj,),
            ground_items=(),
            discoverable_items=(),
        )
        graph = MagicMock()
        graph.graph_id = SpotGraphId.create(1)
        for _ in range(3):
            service._maybe_emit_failure_observation(
                interior=interior,
                object_id=obj_id,
                action_name="x",
                entity_id=EntityId.create(1),
                spot_id=SpotId.create(1),
                graph=graph,
                failure_reason="r",
                current_tick=None,
            )
        assert service._event_publisher.publish_all.call_count == 3
