from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import FreeToAct
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import connect_world_file
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException
from ai_rpg_world.play_session.application.play_state_store import PlayScope, PlayStateSession
from ai_rpg_world.play_session.domain.play_session_exception import CastNotFoundException, TurnRoundsNotFoundException
from ai_rpg_world.play_session.domain.turn_rounds import (
    Acted,
    RoundClosedEvent,
    RoundCount,
    RoundOpenedEvent,
    TurnRounds,
)
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import (
    NoOpenTransactionException,
    PlayStateSessionStillOpenException,
    SqlitePlayStateStore,
    StoredPlayStateMismatchException,
)
from tests.play_session.play_state_examples import (
    GEN,
    HARU,
    MIO,
    SAYO,
    WORLD,
    briefed_cast,
    turn_rounds_in_the_middle_of_round_two,
)


class _Handed:
    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    def __call__(self, events: object) -> None:
        self.events.extend(events)  # type: ignore[call-overload]


def _scope(connection: sqlite3.Connection, handed: _Handed | None = None) -> PlayScope:
    return PlayScope(SqlitePlayStateStore.create(connection), handed or _Handed())


def _new_rounds() -> TurnRounds:
    return TurnRounds(WORLD, round_limit=RoundCount(10), wake_waiting_after=RoundCount(3))


class TestPlayScope:
    """遊びの進行の範囲が、確定したものだけを書き、確定したイベントだけを配ることを保証する (#2346)。"""

    def test_rounds_closed_in_one_range_are_read_in_the_next(self) -> None:
        """巡りを置いた範囲のあと、別の範囲で 1 巡り開いて閉じると、次の範囲で閉じた巡りの数が 1 と読める。"""
        scope = _scope(connect_world_file(":memory:"))
        scope.run(lambda session: session.turn_rounds().save(_new_rounds()))

        def play_one_round(session: object) -> None:
            rounds = session.turn_rounds().get(WORLD)  # type: ignore[attr-defined]
            rounds.open_round({GEN: FreeToAct()})
            rounds.finish_turn(GEN, Acted())
            rounds.close_round()

        scope.run(play_one_round)

        assert scope.run(lambda session: session.turn_rounds().get(WORLD).memento().closed_rounds) == 1

    def test_range_that_raises_leaves_nothing_and_hands_nothing(self) -> None:
        """巡りを開いたあとで例外が出た範囲は、巡りを開いたことを残さず、巡りが開いたイベントも配らない。"""
        handed = _Handed()
        scope = _scope(connect_world_file(":memory:"), handed)
        scope.run(lambda session: session.turn_rounds().save(_new_rounds()))

        def open_then_fail(session: object) -> None:
            session.turn_rounds().get(WORLD).open_round({GEN: FreeToAct()})  # type: ignore[attr-defined]
            raise RuntimeError("the world refused")

        with pytest.raises(RuntimeError):
            scope.run(open_then_fail)

        assert scope.run(lambda session: session.turn_rounds().get(WORLD).memento().open_round) is None
        assert handed.events == []

    def test_events_are_handed_after_the_range_commits_in_the_order_they_happened(self) -> None:
        """巡りを開いて 2 人がターンを終えた範囲を確定すると、巡りが開いたイベントから順に配られる。"""
        handed = _Handed()
        scope = _scope(connect_world_file(":memory:"), handed)
        scope.run(lambda session: session.turn_rounds().save(_new_rounds()))

        def open_and_finish(session: object) -> None:
            rounds = session.turn_rounds().get(WORLD)  # type: ignore[attr-defined]
            rounds.open_round({GEN: FreeToAct(), SAYO: FreeToAct()})
            rounds.finish_turn(SAYO, Acted())
            rounds.finish_turn(GEN, Acted())

        scope.run(open_and_finish)

        assert isinstance(handed.events[0], RoundOpenedEvent)
        assert [getattr(e, "person", None) for e in handed.events[1:]] == [SAYO, GEN]

    def test_missing_cast_and_rounds_are_refused(self) -> None:
        """何も置いていないファイルから配役や巡りを引くと、見つからないと断る。"""
        scope = _scope(connect_world_file(":memory:"))

        with pytest.raises(CastNotFoundException):
            scope.run(lambda session: session.casts().get(WORLD))
        with pytest.raises(TurnRoundsNotFoundException):
            scope.run(lambda session: session.turn_rounds().get(WORLD))


class TestStoredPlayState:
    """遊びの進行の保存先が、開き直しても同じものを読み、合わないファイルや壊れた行を読まないことを保証する (#2346)。"""

    def test_reopened_store_reads_the_same_cast_and_rounds(self, tmp_path: Path) -> None:
        """配役と巡りの途中を書いて接続を閉じ、開き直すと、同じ配役と巡りが読める。"""
        path = tmp_path / "world.sqlite"
        cast, rounds = briefed_cast(), turn_rounds_in_the_middle_of_round_two()
        connection = connect_world_file(path)
        scope = _scope(connection)
        scope.run(lambda session: (session.casts().save(cast), session.turn_rounds().save(rounds)))
        connection.close()

        reopened = connect_world_file(path)
        scope = PlayScope(SqlitePlayStateStore.open(reopened), _Handed())
        read = scope.run(
            lambda session: (session.casts().get(WORLD).memento(), session.turn_rounds().get(WORLD).memento())
        )

        assert read == (cast.memento(), rounds.memento())
        assert scope.run(lambda session: session.turn_rounds().get(WORLD).due_turns()) == (HARU, MIO)

    def test_file_that_already_holds_play_state_is_not_created_again(self) -> None:
        """遊びの進行の版の行があるファイルに、もう一度作ろうとすると断る。"""
        connection = connect_world_file(":memory:")
        SqlitePlayStateStore.create(connection)

        with pytest.raises(StoredPlayStateMismatchException):
            SqlitePlayStateStore.create(connection)

    def test_file_of_another_version_is_not_opened(self) -> None:
        """版が 99 と書かれたファイルは開かない。"""
        connection = connect_world_file(":memory:")
        SqlitePlayStateStore.create(connection)
        connection.execute("UPDATE play_storage SET storage_version = 99")

        with pytest.raises(StoredPlayStateMismatchException):
            SqlitePlayStateStore.open(connection)

    def test_row_the_rounds_refuse_is_reported_as_unreadable(self) -> None:
        """閉じた巡りが 1 つなのに開いている巡りが 5 巡り目の行は、行は読めても巡りが断るので、読めない行として止める。"""
        connection = connect_world_file(":memory:")
        scope = _scope(connection)
        scope.run(lambda session: session.turn_rounds().save(turn_rounds_in_the_middle_of_round_two()))
        state = json.loads(connection.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()[0])
        state["open_round"]["number"] = 5
        connection.execute("UPDATE play_state SET state = ? WHERE kind = 'turn_rounds'", (json.dumps(state),))

        with pytest.raises(StoredMementoUnreadableException):
            scope.run(lambda session: session.turn_rounds().get(WORLD))

    def test_range_cannot_start_while_another_transaction_is_open_on_the_connection(self) -> None:
        """同じ接続で世界の範囲が開いているあいだは、遊びの進行の範囲を始めずに断る。"""
        connection = connect_world_file(":memory:")
        scope = _scope(connection)
        connection.execute("BEGIN")

        with pytest.raises(PlayStateSessionStillOpenException):
            scope.run(lambda session: session.turn_rounds().get(WORLD))


class TestPlayChangesCommittedWithTheWorld:
    """遊びの進行の変更が、同じ接続で開いている世界のトランザクションと一緒に確定し、一緒に巻き戻ることを保証する (#2346)。"""

    def test_round_closed_with_the_world_is_kept_when_the_world_commits(self) -> None:
        """世界のトランザクションの中で巡りを閉じる変更を書き、世界が確定すると、閉じた巡りが 1 と読め、巡りが閉じたイベントが配られる。"""
        connection = connect_world_file(":memory:")
        handed = _Handed()
        scope = _scope(connection, handed)
        scope.run(lambda session: _open_round_for_gen(session))
        handed.events.clear()
        changes = scope.with_the_world(lambda session: session.turn_rounds().get(WORLD).close_round())

        connection.execute("BEGIN")
        changes.write()
        connection.execute("COMMIT")
        changes.hand_off()

        assert scope.run(lambda session: session.turn_rounds().get(WORLD).memento().closed_rounds) == 1
        assert [type(e) for e in handed.events] == [RoundClosedEvent]

    def test_round_closed_with_the_world_is_gone_when_the_world_rolls_back(self) -> None:
        """世界のトランザクションの中で巡りを閉じる変更を書いても、世界が巻き戻ると、巡りは開いたままで、何も配られない。"""
        connection = connect_world_file(":memory:")
        handed = _Handed()
        scope = _scope(connection, handed)
        scope.run(lambda session: _open_round_for_gen(session))
        handed.events.clear()
        changes = scope.with_the_world(lambda session: session.turn_rounds().get(WORLD).close_round())

        connection.execute("BEGIN")
        changes.write()
        connection.execute("ROLLBACK")
        changes.discard()
        changes.hand_off()

        assert scope.run(lambda session: session.turn_rounds().get(WORLD).memento().open_round) is not None
        assert handed.events == []

    def test_changes_cannot_be_written_without_an_open_transaction(self) -> None:
        """世界のトランザクションが開いていないときに変更を書こうとすると、断って何も書かない。"""
        connection = connect_world_file(":memory:")
        scope = _scope(connection)
        scope.run(lambda session: session.turn_rounds().save(_new_rounds()))
        changes = scope.with_the_world(lambda session: session.turn_rounds().get(WORLD).open_round({GEN: FreeToAct()}))

        with pytest.raises(NoOpenTransactionException):
            changes.write()


def _open_round_for_gen(session: PlayStateSession) -> None:
    rounds = _new_rounds()
    rounds.open_round({GEN: FreeToAct()})
    rounds.finish_turn(GEN, Acted())
    session.turn_rounds().save(rounds)
