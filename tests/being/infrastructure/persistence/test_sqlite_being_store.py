"""SqliteBeingStore が、Being の記憶の保存先として守る約束を保証する (#2346、persistence.md)。

約束は実装に依らないので、保存先を差し替えたら同じテストを通す。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from ai_rpg_world.being.application.being_store import BeingScope
from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard
from ai_rpg_world.being.domain.acquaintance import AcquaintanceMetEvent
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import Episode, EpisodeIndex
from ai_rpg_world.being.domain.memo_book import MemoBook, MemoKind
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.visited_places import VisitedPlaces
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import (
    BeingSessionStillOpenException,
    SqliteBeingStore,
    StoredBeingsMismatchException,
)
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingAlreadyStoredException,
    BeingNotFoundException,
    EpisodeConflictException,
    EpisodeNotFoundException,
)
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

GEN = BeingId("being_gen")
SAYO = BeingId("being_sayo")


def _store() -> SqliteBeingStore:
    store = SqliteBeingStore.create(":memory:")
    store.add_being(Being(GEN, Persona(name="ゲン")))
    return store


def _episode(n: int, *, being_id: BeingId = GEN) -> Episode:
    return Episode.write(
        being_id=being_id,
        episode_id=f"{n:06x}aa-1d2e-4f00-8a00-000000000000",
        environment_name="廃坑の山村",
        written_turn=n,
        index=EpisodeIndex(summary=f"出来事 {n}", recall_when="思い出したとき"),
        body=f"出来事 {n} があった。",
    )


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


class TestWithinOneSession:
    """範囲の中で書き換えたものが、同じ範囲の中ですぐ読めることを保証する。"""

    def test_change_is_read_back_within_the_session(self) -> None:
        """範囲の中でゲンがノアに会うと、同じ範囲で名簿を引き直したときにノアがいる。"""
        session = _store().session()
        roster = session.acquaintances().get(GEN)
        roster.meet(environment_name="廃坑の山村", name="ノア", turn=1)

        again = session.acquaintances().get(GEN)

        assert again is roster
        assert again.find(environment_name="廃坑の山村", name="ノア") is not None
        session.roll_back()


class TestCommitAndRollBack:
    """commit が範囲の中で変えた集約を全部書き、roll_back が何も残さないことを保証する。"""

    def test_committed_changes_are_read_by_the_next_session(self) -> None:
        """ある範囲でターンを 2 進めて鐘を聞いて commit すると、次の範囲ではターンが 2 で、短期記憶に鐘がある。save を呼ばなくても書く。"""
        store = _store()
        session = store.session()
        session.memory_turns().advance_turn(GEN)
        session.memory_turns().advance_turn(GEN)
        session.short_term_memories().get(GEN).perceive(_bell(), current_turn=2)
        session.commit()

        next_session = store.session()

        assert next_session.memory_turns().current_turn(GEN) == 2
        assert [e.turn for e in next_session.short_term_memories().get(GEN).experiences] == [3]
        next_session.roll_back()

    def test_rolled_back_changes_leave_nothing(self) -> None:
        """範囲の中でターンを進めメモ帳を空でなくしても、roll_back すれば次の範囲ではどちらも元のまま。"""
        store = _store()
        session = store.session()
        session.memory_turns().advance_turn(GEN)
        session.episodes().add(_episode(1))
        session.roll_back()

        next_session = store.session()

        assert next_session.memory_turns().current_turn(GEN) == 0
        assert next_session.episodes().list_by_being(GEN) == ()
        next_session.roll_back()

    def test_scope_rolls_back_when_the_work_raises(self) -> None:
        """BeingScope の中で例外が出ると、範囲の中の変化は残らず、イベントも配られない。"""
        store = _store()
        handed: list[DomainEvent] = []

        def work(session: object) -> None:
            roster = session.acquaintances().get(GEN)  # type: ignore[attr-defined]
            roster.meet(environment_name="廃坑の山村", name="ノア", turn=1)
            raise RuntimeError("the writer is down")

        with pytest.raises(RuntimeError):
            BeingScope(store, handed.extend).run(work)

        assert handed == []
        assert BeingScope(store, handed.extend).run(lambda s: s.acquaintances().get(GEN).acquaintances) == ()

    def test_commit_returns_events_in_the_order_they_happened(self) -> None:
        """名簿でノアに会い、別の Being の名簿でゲンに会い、またノアに会うと、commit は会った順にイベントを返し、BeingScope はそれを配る。"""
        store = _store()
        handed: list[DomainEvent] = []

        def work(session: object) -> None:
            gens = session.acquaintances().get(GEN)  # type: ignore[attr-defined]
            sayos = session.acquaintances().get(SAYO)  # type: ignore[attr-defined]
            gens.meet(environment_name="廃坑の山村", name="ノア", turn=1)
            sayos.meet(environment_name="廃坑の山村", name="ゲン", turn=1)
            gens.meet(environment_name="廃坑の山村", name="ノア", turn=2)

        BeingScope(store, handed.extend).run(work)

        assert [(type(e), e.acquaintance.name, e.acquaintance.met_count) for e in handed] == [  # type: ignore[attr-defined]
            (AcquaintanceMetEvent, "ノア", 1),
            (AcquaintanceMetEvent, "ゲン", 1),
            (AcquaintanceMetEvent, "ノア", 2),
        ]

    def test_aggregate_only_read_is_not_written(self) -> None:
        """引いただけで書き換えなかった空のメモ帳は、行にしない。"""
        store = _store()
        session = store.session()
        session.memo_books().get(GEN)
        session.commit()

        assert store._connection.execute("SELECT COUNT(*) FROM being_state WHERE kind = 'memo_book'").fetchone()[0] == 0

    def test_new_session_while_one_is_open_is_refused(self) -> None:
        """前の範囲を確定も巻き戻しもしないまま次の範囲を始めると、BeingSessionStillOpenException で止める。"""
        store = _store()
        store.session()

        with pytest.raises(BeingSessionStillOpenException):
            store.session()


class TestEpisodes:
    """範囲の中のエピソードの保存先が、今のリポジトリと同じ決まりを守ることを保証する。"""

    def test_episodes_are_listed_in_the_order_added_across_sessions(self) -> None:
        """前の範囲で 2 件、次の範囲で 1 件足すと、足した順に 3 件並ぶ。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: (s.episodes().add(_episode(1)), s.episodes().add(_episode(2))))
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(3)))

        listed = BeingScope(store, lambda _: None).run(lambda s: s.episodes().list_by_being(GEN))

        assert [e.written_turn for e in listed] == [1, 2, 3]

    def test_same_episode_added_twice_is_refused(self) -> None:
        """前の範囲で足したエピソードをもう一度足すと、EpisodeConflictException で断る。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))

        with pytest.raises(EpisodeConflictException):
            BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))

    def test_same_id_with_a_longer_handle_is_refused(self) -> None:
        """呼び名を伸ばしていても、前の範囲で足したエピソードと ID が同じなら、EpisodeConflictException で断る。"""
        store = _store()
        first = _episode(1)
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(first))
        memento = first.memento()
        longer = Episode.from_memento(replace(memento, handle=f"ep_{memento.episode_id.replace('-', '')[:7]}"))

        with pytest.raises(EpisodeConflictException):
            BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(longer))

    def test_replace_all_leaves_only_the_given_episodes(self) -> None:
        """エピソード 1・2 を持つ Being を、エピソード 3 だけで置き換えると、3 だけが残る。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: (s.episodes().add(_episode(1)), s.episodes().add(_episode(2))))

        BeingScope(store, lambda _: None).run(lambda s: s.episodes().replace_all_by_being(GEN, [_episode(3)]))

        listed = BeingScope(store, lambda _: None).run(lambda s: s.episodes().list_by_being(GEN))
        assert [e.written_turn for e in listed] == [3]


class TestBeings:
    """Being を保存先に一度だけ足し、無い Being は作らないことを保証する。"""

    def test_being_added_twice_is_refused(self) -> None:
        """同じ ID の Being をもう一度足すと、BeingAlreadyStoredException で断る。"""
        with pytest.raises(BeingAlreadyStoredException):
            _store().add_being(Being(GEN, Persona(name="ゲン")))

    def test_being_not_stored_is_not_found(self) -> None:
        """足していない Being を引くと、作らずに BeingNotFoundException で断る。"""
        session = _store().session()

        with pytest.raises(BeingNotFoundException):
            session.beings().get(SAYO)
        session.roll_back()


class TestReopening:
    """書いたファイルを開き直すと同じ記憶が読め、版の違うファイルは開かないことを保証する。"""

    def test_memory_written_to_a_file_is_read_after_reopening(self, tmp_path: Path) -> None:
        """ファイルの保存先に、ターン 3・名簿・チェックポイントを書いて閉じ、開き直すと、同じものが読める。"""
        path = tmp_path / "beings.sqlite"
        store = SqliteBeingStore.create(path)
        store.add_being(Being(GEN, Persona(name="ゲン")))

        def work(session: object) -> None:
            for _ in range(3):
                session.memory_turns().advance_turn(GEN)  # type: ignore[attr-defined]
            session.acquaintances().get(GEN).introduce(  # type: ignore[attr-defined]
                environment_name="廃坑の山村", name="サヨ", turn=3, relation_note="仲間"
            )

        BeingScope(store, lambda _: None).run(work)
        store.mark_checkpoint("3")
        store.close()

        reopened = SqliteBeingStore.open(path)
        turn, names, persona = BeingScope(reopened, lambda _: None).run(
            lambda s: (
                s.memory_turns().current_turn(GEN),
                [a.name for a in s.acquaintances().get(GEN).acquaintances],
                s.beings().get(GEN).persona,
            )
        )

        assert (turn, names, persona, reopened.checkpoint()) == (3, ["サヨ"], Persona(name="ゲン"), "3")

    def test_file_of_another_version_is_not_opened(self, tmp_path: Path) -> None:
        """表の版が今のコードと違うファイルは、開かずに StoredBeingsMismatchException で止める。"""
        path = tmp_path / "beings.sqlite"
        store = SqliteBeingStore.create(path)
        store._connection.execute("UPDATE being_storage SET storage_version = 99")
        store.close()

        with pytest.raises(StoredBeingsMismatchException):
            SqliteBeingStore.open(path)

    def test_file_already_holding_beings_is_not_created_again(self, tmp_path: Path) -> None:
        """もう Being の記憶を持つファイルに create すると、上書きせずに StoredBeingsMismatchException で止める。"""
        path = tmp_path / "beings.sqlite"
        SqliteBeingStore.create(path).close()

        with pytest.raises(StoredBeingsMismatchException):
            SqliteBeingStore.create(path)


class TestBrokenRows:
    """集約を作るときにだけ分かる行の誤りも、読めない行として止めることを保証する (#2346 のコメント)。"""

    def _store_with_state(self, kind: str, state: dict[str, object]) -> SqliteBeingStore:
        store = _store()
        store._connection.execute(
            "INSERT INTO being_state (kind, being_id, key, version, state) VALUES (?, ?, ?, 1, ?)",
            (kind, GEN.value, GEN.value, json.dumps(state, ensure_ascii=False)),
        )
        return store

    def test_roster_with_the_same_person_twice_is_unreadable(self) -> None:
        """同じ相手が 2 人いる知り合いの名簿の行を引くと、StoredMementoUnreadableException で止める。"""
        noa = {
            "environment_name": "廃坑の山村",
            "name": "ノア",
            "how_known": "MET",
            "known_since_turn": 1,
            "name_learned_turn": 1,
            "relation_note": None,
            "met_count": 1,
            "first_met_turn": 1,
            "last_met_turn": 1,
        }
        store = self._store_with_state("acquaintance_roster", {"being_id": GEN.value, "acquaintances": [noa, noa]})
        session = store.session()

        with pytest.raises(StoredMementoUnreadableException):
            session.acquaintances().get(GEN)
        session.roll_back()

    def test_episode_whose_recalls_disagree_is_unreadable(self) -> None:
        """呼び出した回数が 0 なのに最後に呼び出したターンがあるエピソードの行を並べると、StoredMementoUnreadableException で止める。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))
        state = json.loads(
            store._connection.execute("SELECT state FROM being_state WHERE kind = 'episode'").fetchone()[0]
        )
        state["last_recalled_turn"] = 4
        store._connection.execute("UPDATE being_state SET state = ? WHERE kind = 'episode'", (json.dumps(state),))
        session = store.session()

        with pytest.raises(StoredMementoUnreadableException):
            session.episodes().list_by_being(GEN)
        session.roll_back()


class TestMoreEpisodeRules:
    """範囲の中のエピソードの保存先が、今のインメモリのリポジトリと同じく断るものを断ることを保証する。"""

    def test_episodes_added_in_the_session_are_listed_in_order_within_it(self) -> None:
        """前の範囲で 1 件足し、次の範囲で 2 件足すと、その範囲のうちに足した順で 3 件並ぶ。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))
        session = store.session()
        session.episodes().add(_episode(2))
        session.episodes().add(_episode(3))

        assert [e.written_turn for e in session.episodes().list_by_being(GEN)] == [1, 2, 3]
        session.roll_back()

    def test_saving_an_episode_not_in_memory_is_refused(self) -> None:
        """記憶に無いエピソードを save すると、EpisodeNotFoundException で断る。"""
        session = _store().session()

        with pytest.raises(EpisodeNotFoundException):
            session.episodes().save(_episode(1))
        session.roll_back()

    def test_saving_an_unrelated_version_is_refused(self) -> None:
        """同じ ID でも、記憶にある版から呼び出しと目次の直しで行き着けない版を save すると、EpisodeConflictException で断る。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))
        session = store.session()
        stranger = Episode.from_memento(
            replace(_episode(1).memento(), recall_count=0, index=EpisodeIndex(summary="別の話", recall_when="別のとき"))
        )

        with pytest.raises(EpisodeConflictException):
            session.episodes().save(stranger)
        session.roll_back()

    def test_replace_all_with_the_same_id_again_keeps_it(self) -> None:
        """エピソード 1・2 を持つ Being を、エピソード 2・3 で置き換えると、2・3 がこの順で残る。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: (s.episodes().add(_episode(1)), s.episodes().add(_episode(2))))

        BeingScope(store, lambda _: None).run(
            lambda s: s.episodes().replace_all_by_being(GEN, [_episode(2), _episode(3)])
        )

        listed = BeingScope(store, lambda _: None).run(lambda s: s.episodes().list_by_being(GEN))
        assert [e.written_turn for e in listed] == [2, 3]

    @pytest.mark.parametrize("bad", ["duplicate", "stranger"])
    def test_replace_all_refused_changes_nothing(self, bad: str) -> None:
        """重なったエピソードか、別の Being のエピソードで置き換えようとすると EpisodeConflictException で断り、範囲の中でも元のエピソード 1 が残る。"""
        store = _store()
        BeingScope(store, lambda _: None).run(lambda s: s.episodes().add(_episode(1)))
        session = store.session()
        given = [_episode(2), _episode(2)] if bad == "duplicate" else [_episode(2, being_id=SAYO)]

        with pytest.raises(EpisodeConflictException):
            session.episodes().replace_all_by_being(GEN, given)

        assert [e.written_turn for e in session.episodes().list_by_being(GEN)] == [1]
        session.roll_back()


class TestOtherAggregates:
    """短期記憶・メモ帳・訪れた場所・記憶のターン・Being も、書いて確定すると次の範囲で読めることを保証する。"""

    def test_every_kind_written_in_one_session_is_read_in_the_next(self) -> None:
        """範囲の中で、ターンを 2 進め、鐘を聞き、メモを書き、場所を訪れ、サヨを足して確定すると、次の範囲でどれも読める。"""
        store = _store()

        def work(session: object) -> None:
            session.memory_turns().advance_turn(GEN)  # type: ignore[attr-defined]
            session.memory_turns().advance_turn(GEN)  # type: ignore[attr-defined]
            session.short_term_memories().get(GEN).perceive(_bell(), current_turn=2)  # type: ignore[attr-defined]
            session.memo_books().get(GEN).add(  # type: ignore[attr-defined]
                memo_id="3f2a7b9c-1d2e-4f00-8a00-000000000001",
                kind=MemoKind.TODO,
                text="鍵を取る",
                provenance=None,
                turn=2,
                environment_name="廃坑の山村",
            )
            session.visited_places().get(GEN).visit(environment_name="廃坑の山村", place="事務所")  # type: ignore[attr-defined]
            session.beings().add_if_absent(Being(SAYO, Persona(name="サヨ")))  # type: ignore[attr-defined]

        BeingScope(store, lambda _: None).run(work)

        read = BeingScope(store, lambda _: None).run(
            lambda s: (
                s.memory_turns().current_turn(GEN),
                [e.turn for e in s.short_term_memories().get(GEN).experiences],
                [m.text for m in s.memo_books().get(GEN).memos],
                s.visited_places().get(GEN).has_visited(environment_name="廃坑の山村", place="事務所"),
                s.beings().get(SAYO).persona.name,
            )
        )
        assert read == (2, [3], ["鍵を取る"], True, "サヨ")

    def test_add_if_absent_keeps_the_stored_being(self) -> None:
        """もういるゲンを、別の人柄で add_if_absent しても、人柄は元のまま。"""
        store = _store()

        BeingScope(store, lambda _: None).run(lambda s: s.beings().add_if_absent(Being(GEN, Persona(name="ゲンジ"))))

        assert BeingScope(store, lambda _: None).run(lambda s: s.beings().get(GEN).persona.name) == "ゲン"

    def test_replacing_with_empty_memory_and_turn_zero_leaves_no_rows(self) -> None:
        """メモ帳を空で、訪れた場所を空で、記憶のターンを 0 で置き換えると、それぞれの行は残らない。"""
        store = _store()

        def fill(session: object) -> None:
            session.memory_turns().advance_turn(GEN)  # type: ignore[attr-defined]
            session.visited_places().get(GEN).visit(environment_name="廃坑の山村", place="事務所")  # type: ignore[attr-defined]

        def empty(session: object) -> None:
            session.memory_turns().replace_all_by_being(GEN, turn=0)  # type: ignore[attr-defined]
            session.visited_places().replace_all_by_being(VisitedPlaces.empty(GEN))  # type: ignore[attr-defined]
            session.memo_books().replace_all_by_being(MemoBook.empty(GEN))  # type: ignore[attr-defined]

        BeingScope(store, lambda _: None).run(fill)
        BeingScope(store, lambda _: None).run(empty)

        kinds = {row[0] for row in store._connection.execute("SELECT kind FROM being_state")}
        assert kinds == {"being"}


class TestHandoffOnRollBack:
    """巻き戻した範囲で出たイベントを、配り手に渡さないことを保証する。"""

    def test_events_raised_before_the_failure_are_not_handed_off(self) -> None:
        """範囲の中でゲンがノアに会ってイベントがたまったあとに例外が出ると、そのイベントは配られない。"""
        store = _store()
        handed: list[DomainEvent] = []

        def work(session: object) -> None:
            session.acquaintances().get(GEN).meet(environment_name="廃坑の山村", name="ノア", turn=1)  # type: ignore[attr-defined]
            assert session.acquaintances().get(GEN).get_events()  # type: ignore[attr-defined]
            raise RuntimeError("the world refused")

        with pytest.raises(RuntimeError):
            BeingScope(store, handed.extend).run(work)

        assert handed == []
