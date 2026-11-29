from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from ai_rpg_world.persistence.aggregate_codecs import StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException
from ai_rpg_world.play_session.domain.cast import Cast
from ai_rpg_world.play_session.domain.turn_rounds import RoundCount, RoundsStoppedAs, TurnRounds
from ai_rpg_world.play_session.infrastructure.persistence.play_session_codecs import PLAY_SESSION_CODECS
from tests.play_session.play_state_examples import WORLD, briefed_cast, turn_rounds_in_the_middle_of_round_two


def _rewritten(stored: StoredMemento, change: Callable[[dict[str, object]], None]) -> StoredMemento:
    state = json.loads(stored.state)
    change(state)
    return replace(stored, state=json.dumps(state, ensure_ascii=False))


class TestRoundTrip:
    """配役と巡りの memento が、JSON の行にして読み戻しても元と同じになることを保証する (#2346)。"""

    def test_turn_rounds_in_the_middle_of_a_round_survive_a_round_trip(self) -> None:
        """2 巡り目の途中の巡りを行にして読み戻すと、元の memento と等しく、巡りを作り直せる。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()

        read = PLAY_SESSION_CODECS.memento(PLAY_SESSION_CODECS.stored(memento), type(memento))

        assert read == memento
        assert TurnRounds.from_memento(read).memento() == memento

    def test_briefed_cast_survives_a_round_trip(self) -> None:
        """人の穴のある案内を含む配役を行にして読み戻すと、元の memento と等しく、配役を作り直せる。"""
        memento = briefed_cast().memento()

        read = PLAY_SESSION_CODECS.memento(PLAY_SESSION_CODECS.stored(memento), type(memento))

        assert read == memento
        assert Cast.from_memento(read).memento() == memento

    def test_turn_rounds_row_shows_the_open_round_and_the_held_call(self) -> None:
        """巡りの行には、開いている巡りの番号と、ミオに預かった呼びかけの本文が、人の穴を残したまま入る。"""
        state = json.loads(PLAY_SESSION_CODECS.stored(turn_rounds_in_the_middle_of_round_two().memento()).state)

        assert (state["closed_rounds"], state["open_round"]["number"]) == (1, 2)
        assert [o["body"]["template"] for o in state["held"]["held"]["mio"]] == ["{caller}が「ミオ、こっちだ」と呼んだ"]

    def test_stopped_rounds_survive_a_round_trip(self) -> None:
        """中断した巡りを行にして読み戻すと、止め方が中断のまま、元の memento と等しい。"""
        rounds = TurnRounds(WORLD, round_limit=RoundCount(1), wake_waiting_after=RoundCount(3))
        rounds.stop(RoundsStoppedAs.INTERRUPTED)
        memento = rounds.memento()

        read = PLAY_SESSION_CODECS.memento(PLAY_SESSION_CODECS.stored(memento), type(memento))

        assert read == memento
        assert json.loads(PLAY_SESSION_CODECS.stored(memento).state)["stopped_as"] == "INTERRUPTED"


class TestUnreadableRows:
    """壊れた配役と巡りの行を、読み捨てずに StoredMementoUnreadableException で止めることを保証する (#2346)。"""

    def test_turn_rounds_row_with_an_unknown_key_is_refused(self) -> None:
        """知らないキーのある巡りの行は読まない。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), lambda state: state.update(paused=True))

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    def test_unknown_way_of_stopping_is_refused(self) -> None:
        """止め方に知らない名前 (paused) が書かれた巡りの行は読まない。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), lambda state: state.update(stopped_as="paused"))

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    def test_unknown_skip_reason_is_refused(self) -> None:
        """待っている理由に知らない名前が書かれた巡りの行は読まない。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()

        def change(state: dict[str, object]) -> None:
            state["waiting"]["sayo"]["reason"] = "sleeping"  # type: ignore[index]

        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), change)

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    def test_round_limit_the_domain_refuses_is_reported_as_unreadable(self) -> None:
        """巡りの上限 0 のように遊びの進行が断る値は、ドメイン例外ではなく、読めない行として止める。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), lambda state: state.update(round_limit=0))

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    def test_blank_being_name_in_the_cast_is_reported_as_unreadable(self) -> None:
        """配役の Being の名前が空白の行は、読めない行として止める。"""
        memento = briefed_cast().memento()

        def change(state: dict[str, object]) -> None:
            state["members"][0]["being_name"] = " "  # type: ignore[index]

        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), change)

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    @pytest.mark.parametrize("field", ["person", "being_id"])
    def test_blank_person_or_being_id_in_the_cast_is_reported_as_unreadable(self, field: str) -> None:
        """配役の人や Being の ID が空白の行は、世界と Being の型が断るので、読めない行として止める。"""
        memento = briefed_cast().memento()

        def change(state: dict[str, object]) -> None:
            state["members"][0][field] = " "  # type: ignore[index]

        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), change)

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))

    def test_orientation_text_with_a_missing_person_is_reported_as_unreadable(self) -> None:
        """案内の人の穴と人の印が合わない行は、契約の型が断るので、読めない行として止める。"""
        memento = briefed_cast().memento()

        def change(state: dict[str, object]) -> None:
            state["briefings"][0]["orientation"][1]["text"]["people"].pop("b")  # type: ignore[index]

        stored = _rewritten(PLAY_SESSION_CODECS.stored(memento), change)

        with pytest.raises(StoredMementoUnreadableException):
            PLAY_SESSION_CODECS.memento(stored, type(memento))
