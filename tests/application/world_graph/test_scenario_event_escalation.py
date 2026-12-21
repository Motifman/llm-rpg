"""連鎖で起きる出来事の予約を、進捗の保存先が指定どおりに出し入れすることを保証する。"""

from __future__ import annotations

from ai_rpg_world.application.world_graph.spot_graph_scenario_event_progress_store import (
    InMemorySpotGraphScenarioEventProgressStore,
)


class TestProgressStoreScheduling:
    """InMemorySpotGraphScenarioEventProgressStore のスケジュール機能テスト"""

    def test_schedule_and_due(self) -> None:
        """スケジュールしたイベントが指定tickでdueになること"""
        store = InMemorySpotGraphScenarioEventProgressStore()
        store.schedule("ev1", fire_at_tick=10)
        assert store.due_event_ids(9) == []
        assert store.due_event_ids(10) == ["ev1"]
        assert store.due_event_ids(15) == ["ev1"]

    def test_unschedule(self) -> None:
        """unscheduleでイベントが除去されること"""
        store = InMemorySpotGraphScenarioEventProgressStore()
        store.schedule("ev1", fire_at_tick=10)
        store.unschedule("ev1")
        assert store.due_event_ids(10) == []

    def test_multiple_schedules(self) -> None:
        """複数イベントが独立にスケジュールされること"""
        store = InMemorySpotGraphScenarioEventProgressStore()
        store.schedule("ev1", fire_at_tick=5)
        store.schedule("ev2", fire_at_tick=10)
        assert set(store.due_event_ids(10)) == {"ev1", "ev2"}
        assert store.due_event_ids(7) == ["ev1"]
