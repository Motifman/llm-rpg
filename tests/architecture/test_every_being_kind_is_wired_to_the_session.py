"""Being の記憶の保存先に登録したすべての種類 (kind) が、範囲 (BeingSession) のどれかのリポジトリから読み書きされることを見張る (#2346)。

codec を足して範囲のリポジトリの配線を忘れると、その記憶は書かれず、run を開き直すと静かに途切れる (CLAUDE.md の
「BeingId をキーに持つ保存先を足すとき」)。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from ai_rpg_world.being.application.being_store import BeingSession
from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import Episode, EpisodeIndex
from ai_rpg_world.being.domain.memo_book import MemoKind
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.infrastructure.persistence.being_codecs import BEING_CODECS
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore

GEN = BeingId("being_gen")


def _bell() -> Observation:
    return Observation(
        body="鐘が鳴った",
        route=SeenOrHeard(),
        time=ObservedTime(display="1日目 朝"),
        subject_is_self=False,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=UNKNOWN,
    )


def _write_being(session: BeingSession) -> None:
    session.beings().add_if_absent(Being(BeingId("being_sayo"), Persona(name="サヨ")))


def _write_memory_turn(session: BeingSession) -> None:
    session.memory_turns().advance_turn(GEN)


def _write_short_term_memory(session: BeingSession) -> None:
    session.short_term_memories().get(GEN).perceive(_bell(), current_turn=0)


def _write_episode(session: BeingSession) -> None:
    session.episodes().add(
        Episode.write(
            being_id=GEN,
            episode_id="3f2a7b9c-1d2e-4f00-8a00-000000000001",
            environment_name="廃坑の山村",
            written_turn=1,
            index=EpisodeIndex(summary="鐘を聞いた", recall_when="鐘の話が出たとき"),
            body="鐘が鳴った。",
        )
    )


def _write_memo_book(session: BeingSession) -> None:
    session.memo_books().get(GEN).add(
        memo_id="3f2a7b9c-1d2e-4f00-8a00-000000000001",
        kind=MemoKind.TODO,
        text="鐘を見に行く",
        provenance=None,
        turn=1,
        environment_name="廃坑の山村",
    )


def _write_acquaintance_roster(session: BeingSession) -> None:
    session.acquaintances().get(GEN).meet(environment_name="廃坑の山村", name="ノア", turn=1)


def _write_visited_places(session: BeingSession) -> None:
    session.visited_places().get(GEN).visit(environment_name="廃坑の山村", place="鐘楼", ways_out=())


_WRITERS: dict[str, Callable[[BeingSession], None]] = {
    "being": _write_being,
    "memory_turn": _write_memory_turn,
    "short_term_memory": _write_short_term_memory,
    "episode": _write_episode,
    "memo_book": _write_memo_book,
    "acquaintance_roster": _write_acquaintance_roster,
    "visited_places": _write_visited_places,
}


def test_every_registered_kind_has_a_writer() -> None:
    """登録したすべての種類に、範囲のリポジトリを通して書く手順がある。codec だけ足して配線を忘れると落ちる。"""
    registered = {BEING_CODECS.kind_of(memento_type) for memento_type in BEING_CODECS.memento_types()}

    assert registered == set(_WRITERS)


_READERS: dict[str, Callable[[BeingSession], object]] = {
    "being": lambda s: s.beings().get(BeingId("being_sayo")).persona.name,
    "memory_turn": lambda s: s.memory_turns().current_turn(GEN),
    "short_term_memory": lambda s: len(s.short_term_memories().get(GEN).experiences),
    "episode": lambda s: len(s.episodes().list_by_being(GEN)),
    "memo_book": lambda s: len(s.memo_books().get(GEN).memos),
    "acquaintance_roster": lambda s: len(s.acquaintances().get(GEN).acquaintances),
    "visited_places": lambda s: len(s.visited_places().get(GEN).places),
}

_READ_AFTER_WRITING: dict[str, object] = {
    "being": "サヨ",
    "memory_turn": 1,
    "short_term_memory": 1,
    "episode": 1,
    "memo_book": 1,
    "acquaintance_roster": 1,
    "visited_places": 1,
}


def test_every_writer_has_a_reader() -> None:
    """書く手順のある種類には、どれも読み戻す手順がある。"""
    assert set(_READERS) == set(_WRITERS) == set(_READ_AFTER_WRITING)


@pytest.mark.parametrize("kind", sorted(_WRITERS))
def test_written_kind_is_read_back_by_the_next_session(kind: str) -> None:
    """範囲のリポジトリを通して書いて確定すると、その種類の行が残り、次の範囲で同じリポジトリから読み戻せる。"""
    store = SqliteBeingStore.create(":memory:")
    store.add_being(Being(GEN, Persona(name="ゲン")))
    rows_before = _rows(store, kind)
    session = store.session()

    _WRITERS[kind](session)
    session.commit()
    next_session = store.session()
    read = _READERS[kind](next_session)
    next_session.roll_back()

    assert _rows(store, kind) == rows_before + 1
    assert read == _READ_AFTER_WRITING[kind]


def _rows(store: SqliteBeingStore, kind: str) -> int:
    count: int = store._connection.execute("SELECT COUNT(*) FROM being_state WHERE kind = ?", (kind,)).fetchone()[0]
    return count
