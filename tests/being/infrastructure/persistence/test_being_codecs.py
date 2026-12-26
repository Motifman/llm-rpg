from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from ai_rpg_world.being.domain.acquaintance import AcquaintanceRoster
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import Episode, EpisodeIndex
from ai_rpg_world.being.domain.memo_book import MemoBook, MemoCertainty, MemoKind, MemoProvenance, MemoSource
from ai_rpg_world.being.domain.memory_turn import MemoryTurn
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.visited_places import VisitedPlaces
from ai_rpg_world.being.infrastructure.persistence.being_codecs import BEING_CODECS
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

GEN = BeingId("being_gen")


def _being() -> Being:
    return Being(
        GEN,
        Persona(
            name="ゲン",
            first_person="俺",
            speech="ぶっきらぼう",
            traits=("短気", "義理堅い"),
            values=("仲間",),
            fears=("暗がり",),
            background="坑夫の家に生まれた",
        ),
        BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村", known_facts="坑道は暗い。"),
    )


def _bare_being() -> Being:
    return Being(GEN, Persona(name="ゲン"))


def _memory_turn() -> MemoryTurn:
    return MemoryTurn(GEN, 12)


def _episode() -> Episode:
    episode = Episode.write(
        being_id=GEN,
        episode_id="3f2a7b9c-1d2e-4f00-8a00-000000000001",
        environment_name="廃坑の山村",
        written_turn=5,
        index=EpisodeIndex(summary="金庫の番号を探した", recall_when="金庫の話が出たとき"),
        body="棚の裏に紙が貼ってあった。",
    )
    episode.recall(turn=7)
    episode.revise_index(EpisodeIndex(summary="金庫の番号の半分", recall_when="番号の話が出たとき"), turn=8)
    return episode


def _memo_book() -> MemoBook:
    book = MemoBook.empty(GEN)
    book.add(
        memo_id="3f2a7b9c-1d2e-4f00-8a00-000000000001",
        kind=MemoKind.TODO,
        text="事務所で鍵を取る",
        provenance=None,
        turn=3,
        environment_name="廃坑の山村",
    )
    book.add(
        memo_id="91c0de00-1d2e-4f00-8a00-000000000002",
        kind=MemoKind.FACT,
        text="鍵は事務所にある",
        provenance=MemoProvenance(source=MemoSource.HEARD, certainty=MemoCertainty.GUESS, source_from="サヨ"),
        turn=4,
        environment_name="廃坑の山村",
    )
    book.add(
        memo_id="a5d0de00-1d2e-4f00-8a00-000000000003",
        kind=MemoKind.FACT,
        text="水門が開くと近道は水に浸かる",
        provenance=MemoProvenance(source=MemoSource.KNOWN, certainty=MemoCertainty.SURE),
        turn=5,
        environment_name="廃坑の山村",
    )
    book.edit(book.memos[0].handle, text="事務所で鍵を二本取る", turn=6)
    return book


def _roster() -> AcquaintanceRoster:
    roster = AcquaintanceRoster.empty(GEN)
    roster.introduce(environment_name="廃坑の山村", name="サヨ", turn=0, relation_note="仲間")
    roster.meet(environment_name="廃坑の山村", name="ハル", turn=2, knows_name=False)
    roster.meet(environment_name="廃坑の山村", name="ハル", turn=4, knows_name=False)
    return roster


def _visited_places() -> VisitedPlaces:
    places = VisitedPlaces.empty(GEN)
    places.visit(environment_name="廃坑の山村", place="南の坑道", ways_out=())
    places.visit(environment_name="廃坑の山村", place="事務所", ways_out=("南の坑道",))
    return places


_AGGREGATES: dict[str, Callable[[], object]] = {
    "being": _being,
    "being_outside_any_environment": _bare_being,
    "memory_turn": _memory_turn,
    "episode": _episode,
    "memo_book": _memo_book,
    "acquaintance_roster": _roster,
    "visited_places": _visited_places,
}


class TestRoundTrip:
    """Being の集約の memento が、JSON に書いて読み戻しても元と同じになることを保証する (#2346)。"""

    @pytest.mark.parametrize("build", _AGGREGATES.values(), ids=_AGGREGATES.keys())
    def test_memento_survives_a_round_trip(self, build: Callable[[], object]) -> None:
        """状態を変えた集約の memento を JSON の行にして読み戻すと、元の memento と等しく、集約を作り直せる。"""
        aggregate = build()
        memento = aggregate.memento()  # type: ignore[attr-defined]

        read = BEING_CODECS.memento(BEING_CODECS.stored(memento), type(memento))

        assert read == memento
        assert type(aggregate).from_memento(read).memento() == memento  # type: ignore[attr-defined]

    def test_episode_row_keeps_recalls_and_index_history(self) -> None:
        """エピソードの行には、呼び出した回数・最後に呼び出したターン・直す前の目次が入る。"""
        state = json.loads(BEING_CODECS.stored(_episode().memento()).state)

        assert (state["recall_count"], state["last_recalled_turn"]) == (1, 7)
        assert state["index_history"] == [
            {"previous": {"summary": "金庫の番号を探した", "recall_when": "金庫の話が出たとき"}, "revised_turn": 8}
        ]


def _rewritten(stored: StoredMemento, change: Callable[[dict[str, object]], None]) -> StoredMemento:
    state = json.loads(stored.state)
    change(state)
    return replace(stored, state=json.dumps(state, ensure_ascii=False))


class TestUnreadableRows:
    """壊れた Being の行を、読み捨てずに StoredMementoUnreadableException で止めることを保証する (#2346)。"""

    def test_row_with_an_unknown_key_is_refused(self) -> None:
        """知らないキーのある Being の行は読まない。"""
        stored = _rewritten(BEING_CODECS.stored(_being().memento()), lambda state: state.update(mood="眠い"))

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_being().memento()))

    def test_row_missing_a_key_is_refused(self) -> None:
        """人柄の一人称のキーが無い Being の行は、None として読まずに止める。"""
        stored = _rewritten(BEING_CODECS.stored(_being().memento()), lambda state: state["persona"].pop("first_person"))  # type: ignore[union-attr, attr-defined]

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_being().memento()))

    def test_row_with_another_version_is_refused(self) -> None:
        """今のコードと版が違うメモ帳の行は読まない。"""
        stored = replace(BEING_CODECS.stored(_memo_book().memento()), version=99)

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_memo_book().memento()))

    def test_value_the_domain_refuses_is_reported_as_unreadable(self) -> None:
        """負の記憶のターンのように集約が断る値は、Being のドメイン例外ではなく、読めない行として止める。"""
        stored = _rewritten(BEING_CODECS.stored(_memory_turn().memento()), lambda state: state.update(turn=-1))

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_memory_turn().memento()))

    def test_blank_name_the_persona_refuses_is_reported_as_unreadable(self) -> None:
        """空の名前のように人柄が断る値も、読めない行として止める。"""
        stored = _rewritten(BEING_CODECS.stored(_being().memento()), lambda state: state["persona"].update(name=" "))  # type: ignore[union-attr, attr-defined]

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_being().memento()))

    def test_null_in_a_field_that_needs_a_value_is_refused(self) -> None:
        """人柄の名前のように値の要る欄が null の行は、None として読まずに止める。"""
        stored = _rewritten(BEING_CODECS.stored(_being().memento()), lambda state: state["persona"].update(name=None))  # type: ignore[union-attr, attr-defined]

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_being().memento()))

    def test_unknown_enum_name_is_refused(self) -> None:
        """知り合いの知り方に知らない名前が書かれた行は読まない。"""

        def change(state: dict[str, object]) -> None:
            state["acquaintances"][0]["how_known"] = "SEEN"  # type: ignore[index]

        stored = _rewritten(BEING_CODECS.stored(_roster().memento()), change)

        with pytest.raises(StoredMementoUnreadableException):
            BEING_CODECS.memento(stored, type(_roster().memento()))
