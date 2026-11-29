from __future__ import annotations

import pytest

from ai_rpg_world.game_world.application import accept_world_time_passage
from ai_rpg_world.game_world.application.accept_world_time_passage import WorldTimePassageRefused, WorldTimePassed
from ai_rpg_world.game_world.application.settle_world_conditions import WorldConditionsDidNotSettleError
from ai_rpg_world.game_world.domain.value_object import Ticks
from ai_rpg_world.game_world.domain.world_progress.world_clock import WorldTickAdvancedEvent
from ai_rpg_world.game_world.domain.world_records import WorldFlagRaisedEvent
from tests.game_world.application.changes_recorded import ChangesRecorded
from tests.game_world.application.world_for_accepting_tests import GUST, WORLD_ENDED, WorldForAccepting


class TestAcceptWorldTimePassage:
    """AcceptWorldTimePassage が、時間を 1 つ進めて落ち着かせ、世界が終わったあとは断ることを保証する。"""

    def test_passing_time_advances_clock_and_settles_chance_happenings(self) -> None:
        """時間を進めると WorldTimePassed が返り、時計が 1 進み、時間のあとにだけ確かめる偶然の風の出来事が発火する。"""
        world = WorldForAccepting()
        before = world.now()

        reply = world.pass_time()

        assert reply == WorldTimePassed()
        assert world.now() == before + Ticks(1)
        assert world.is_raised(GUST) is True

    def test_passing_time_after_world_ended_is_refused_and_clock_stays(self) -> None:
        """世界が終わったあとに時間を進めようとすると WORLD_ALREADY_ENDED で断られ、時計は進まず、風も吹かず、何も配られない。"""
        world = WorldForAccepting()
        world.end_world()
        before = world.now()

        reply = world.pass_time()

        assert reply == WorldTimePassageRefused(WORLD_ENDED)
        assert world.now() == before
        assert world.is_raised(GUST) is False
        assert world.events == []

    def test_time_and_the_gust_reach_receiver_as_separate_parts(self) -> None:
        """時間を進めると、時計が進んだまとまりと、風の出来事のまとまりが、この順に別々に受け口へ渡る。風の発火のイベントが時の経過の 1 つずつに分かれない。"""
        world = WorldForAccepting()

        world.pass_time()

        assert len(world.batches) == 2
        assert any(isinstance(event, WorldTickAdvancedEvent) for event in world.batches[0])
        assert not any(isinstance(event, WorldTickAdvancedEvent) for event in world.batches[1])
        assert any(isinstance(event, WorldFlagRaisedEvent) for event in world.batches[1])

    def test_changes_ride_along_with_passing_time(self) -> None:
        """一緒に確定する変更を渡して時間を進めると、変更は書かれ、時間と風のまとまりを配ったあとに配られる。"""
        world = WorldForAccepting()
        changes = ChangesRecorded(seen_at_hand_off=lambda: len(world.batches))

        world.pass_time(changes)

        assert changes.calls == ["write", "hand_off"]
        assert changes.seen_at_hand_off == 2

    def test_changes_are_kept_when_the_ended_world_refuses_to_pass_time(self) -> None:
        """終わった世界で時間を進めようとして断られても、一緒に確定する変更は書かれて配られる (巡りは閉じ、世界は終わったまま)。"""
        world = WorldForAccepting()
        world.end_world()
        changes = ChangesRecorded()

        reply = world.pass_time(changes)

        assert reply == WorldTimePassageRefused(WORLD_ENDED)
        assert changes.calls == ["write", "hand_off"]

    def test_failure_while_settling_leaves_the_clock_where_it_was(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """落ち着かせるところで例外が出ると、時計も進まず、一緒に確定する変更は書かれずに捨てられ、例外が呼び出し元に届く。"""
        world = WorldForAccepting()
        before = world.now()
        changes = ChangesRecorded()

        def fail(*_: object) -> None:
            raise WorldConditionsDidNotSettleError("settling kept firing")

        monkeypatch.setattr(accept_world_time_passage, "settle_in", fail)

        with pytest.raises(WorldConditionsDidNotSettleError):
            world.pass_time(changes)

        assert world.now() == before
        assert changes.calls == ["discard"]
