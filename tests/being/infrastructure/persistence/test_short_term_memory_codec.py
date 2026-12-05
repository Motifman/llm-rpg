from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from ai_rpg_world.being.contract import (
    UNKNOWN,
    ActionTaken,
    AgentMove,
    EnvironmentNotice,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    OwnBodyState,
    SeenOrHeard,
    ToldOrWritten,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.old_world_preformatted_line import OldWorldPreformattedLine
from ai_rpg_world.being.domain.short_term_memory import (
    Attempt,
    AttemptTaken,
    AwaitedBackstory,
    Backstory,
    Lapse,
    Perception,
    ShortTermMemory,
    ShortTermMemoryMemento,
)
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.being.infrastructure.persistence.being_codecs import BEING_CODECS
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import (
    MementoNotStorableException,
    StoredMementoUnreadableException,
)

GEN = BeingId("being_gen")
MORNING = ObservedTime(display="1日目 朝")


def _observation(route: object, **fields: object) -> Observation:
    base: dict[str, object] = {
        "body": "ミオが坑道から戻ってきた",
        "route": route,
        "time": MORNING,
        "subject_is_self": False,
        "subject_name": UNKNOWN,
        "source": UNKNOWN,
        "place": UNKNOWN,
        "addressed_to_self": UNKNOWN,
    }
    return Observation(**{**base, **fields})  # type: ignore[arg-type]


def _every_part() -> ShortTermMemory:
    """5 つの経路、分かる欄と「不明」の両方、入れ子の引数、起きた順のあるものと無いもの、出来事の 3 つの種類、返事のある 1 手と無い 1 手、いきさつ、待っているいきさつ、印を持つ短期記憶。"""
    experiences = (
        Perception(
            turn=11,
            observation=_observation(
                SeenOrHeard(),
                subject_name="ミオ",
                source="ミオ",
                place="坑道の入口",
                addressed_to_self=False,
                body_if_subject_unknown="誰かが坑道から戻ってきた",
                wants_wake=True,
                time=ObservedTime(display="1日目 朝", seconds=21600.5),
            ),
        ),
        Perception(
            turn=11,
            observation=_observation(
                ToldOrWritten(), subject_name="カイト", withheld_if_subject_unknown=True, wants_wake=False
            ),
        ),
        Perception(turn=11, observation=_observation(OwnBodyState(), body="少し空腹だ", subject_is_self=True)),
        Perception(
            turn=11,
            observation=_observation(
                EnvironmentNotice(),
                body="日が暮れた",
                order=OccurrenceOrder(environment="廃坑の山村", value=1729000000),
            ),
        ),
        Attempt(
            turn=11,
            move=AgentMove(
                call_id="call-1",
                tool_name="interact",
                arguments={"target": "扉", "options": {"force": True, "tries": [1, 2.5, None, "again"]}},
                expectation="扉が開く",
                inner_thought="鍵が要るかもしれない",
            ),
            memo_rejections=("「メモを足す」は書けなかった（理由: text が空）",),
            call_text='interact(target="扉")',
            response=AttemptTaken(
                ActionTaken(
                    call_id="call-1",
                    action_summary="「扉」に働きかけた",
                    accepted=False,
                    time=MORNING,
                    order=OccurrenceOrder(environment="廃坑の山村", value=1729000001.5),
                )
            ),
        ),
        Perception(
            turn=11,
            observation=_observation(
                OwnAction(), body="扉は開かなかった", subject_is_self=True, addressed_to_self=True
            ),
        ),
        Attempt(
            turn=12,
            move=AgentMove(call_id="call-2", tool_name="speak", arguments={}),
            response=AttemptTaken(ActionTaken(call_id="call-2", action_summary=None, accepted=True, time=MORNING)),
        ),
        Attempt(turn=13, move=AgentMove(call_id="call-3", tool_name="interact", arguments={"target": "弁"})),
        Lapse(
            turn=14,
            body="迷って決められなかった",
            time=MORNING,
            order=OccurrenceOrder(environment="廃坑の山村", value=1729000003.0),
        ),
    )
    return ShortTermMemory(
        GEN,
        experiences=experiences,
        backstories=(
            Backstory(flow="坑道の奥で鍵を探していた", mood="少し焦っている", written_turn=10, until_turn=10),
        ),
        recent_from=11,
        awaiting=Attempt(turn=15, move=AgentMove(call_id="call-5", tool_name="wait", arguments={}), call_text="wait()"),
        awaited_backstory=AwaitedBackstory(until_turn=20, since_turn=30),
        written_in_episodes=TurnsWrittenInEpisodes(
            (TurnSpan(first_turn=1, until_turn=4), TurnSpan(first_turn=8, until_turn=12))
        ),
    )


class TestRoundTrip:
    """ShortTermMemory の memento が、JSON に書いて読み戻しても元と同じになることを保証する (#2346)。"""

    def test_every_part_survives_a_round_trip(self) -> None:
        """すべての種類の出来事と欄を持つ短期記憶の memento を JSON の行にして読み戻すと、元と等しく、集約を作り直せる。"""
        memento = _every_part().memento()

        read = BEING_CODECS.memento(BEING_CODECS.stored(memento), ShortTermMemoryMemento)

        assert read == memento
        assert ShortTermMemory.from_memento(read).memento() == memento

    def test_empty_memory_survives_a_round_trip(self) -> None:
        """まだ何も覚えていない短期記憶も、読み戻すと元と等しい。"""
        memento = ShortTermMemory.empty(GEN).memento()

        assert BEING_CODECS.memento(BEING_CODECS.stored(memento), ShortTermMemoryMemento) == memento

    def test_unknown_fields_are_written_as_null(self) -> None:
        """観測の「不明」の欄は null で書く。"""
        state = json.loads(BEING_CODECS.stored(_every_part().memento()).state)

        observation = state["experiences"][2]["perception"]["observation"]
        assert (observation["subject_name"], observation["addressed_to_self"]) == (None, None)


class TestUnstorableResponses:
    """古い世界の 1 手の返事を、新しい保存先には書かないことを保証する (#2346)。"""

    def test_old_world_line_is_not_stored(self) -> None:
        """古い世界の行で答えた 1 手を持つ短期記憶は、書こうとすると MementoNotStorableException を投げる。"""
        attempt = Attempt(
            turn=1,
            move=AgentMove(call_id="call-1", tool_name="memo_add", arguments={}),
            response=OldWorldPreformattedLine(call_id="call-1", body="[行動] メモを書いた", time=MORNING),
        )
        memento = ShortTermMemory(GEN, experiences=(attempt,)).memento()

        with pytest.raises(MementoNotStorableException):
            BEING_CODECS.stored(memento)


def _rewritten(stored: StoredMemento, change: Callable[[dict[str, object]], None]) -> StoredMemento:
    state = json.loads(stored.state)
    change(state)
    return replace(stored, state=json.dumps(state, ensure_ascii=False))


def _read(stored: StoredMemento) -> ShortTermMemoryMemento:
    return BEING_CODECS.memento(stored, ShortTermMemoryMemento)


class TestUnreadableRows:
    """壊れた短期記憶の行を、読み捨てずに StoredMementoUnreadableException で止めることを保証する (#2346)。"""

    def test_unknown_route_tag_is_refused(self) -> None:
        """観測の経路に知らない名前が書かれた行は読まない。"""

        def change(state: dict[str, object]) -> None:
            state["experiences"][0]["perception"]["observation"]["route"] = {"smelled": {}}  # type: ignore[index]

        with pytest.raises(StoredMementoUnreadableException):
            _read(_rewritten(BEING_CODECS.stored(_every_part().memento()), change))

    def test_observation_missing_a_key_is_refused(self) -> None:
        """起きた順のキーが無い観測の行は、None として読まずに止める。"""

        def change(state: dict[str, object]) -> None:
            state["experiences"][0]["perception"]["observation"].pop("order")  # type: ignore[index]

        with pytest.raises(StoredMementoUnreadableException):
            _read(_rewritten(BEING_CODECS.stored(_every_part().memento()), change))

    def test_value_the_contract_refuses_is_reported_as_unreadable(self) -> None:
        """空の環境の名前の起きた順のように、契約の型が断る値も、読めない行として止める。"""

        def change(state: dict[str, object]) -> None:
            state["experiences"][3]["perception"]["observation"]["order"]["environment"] = " "  # type: ignore[index]

        with pytest.raises(StoredMementoUnreadableException):
            _read(_rewritten(BEING_CODECS.stored(_every_part().memento()), change))

    def test_unknown_key_is_refused(self) -> None:
        """短期記憶の行に知らないキーがあれば読まない。"""
        with pytest.raises(StoredMementoUnreadableException):
            _read(_rewritten(BEING_CODECS.stored(_every_part().memento()), lambda state: state.update(mood="眠い")))

    @pytest.mark.parametrize("seconds", [True, 10**400, "21600"], ids=["bool", "too_many_digits", "text"])
    def test_seconds_that_are_not_a_finite_number_are_refused(self, seconds: object) -> None:
        """観測の時刻の秒が、真偽値・桁の大きすぎる整数・文字列の行は、ほかの例外を漏らさず読めない行として止める。"""

        def change(state: dict[str, object]) -> None:
            state["experiences"][0]["perception"]["observation"]["time"]["seconds"] = seconds  # type: ignore[index]

        stored = _rewritten(BEING_CODECS.stored(_every_part().memento()), change)

        with pytest.raises(StoredMementoUnreadableException):
            _read(stored)

    def test_old_world_line_in_a_row_is_refused(self) -> None:
        """古い世界の行の返事が書かれた行は読まない。"""

        def change(state: dict[str, object]) -> None:
            state["experiences"][4]["attempt"]["response"] = {"old_world_line": {}}  # type: ignore[index]

        with pytest.raises(StoredMementoUnreadableException):
            _read(_rewritten(BEING_CODECS.stored(_every_part().memento()), change))
