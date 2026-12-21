from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.world_store import AggregateWithMemento, WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.objects_and_items import ItemSerialCounter
from ai_rpg_world.game_world.domain.people.names_known_by_person import NamesKnownByPerson
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.world_progress import WorldEndedEvent, WorldEnding, WorldEndingMemento
from ai_rpg_world.game_world.domain.world_records import WorldFlagLoweredEvent, WorldFlagRaisedEvent, WorldFlags
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import (
    _ONE_PER_WORLD,
    _OWNER_OF_MEMENTO,
    STORAGE_VERSION,
    SqliteWorldStore,
)
from ai_rpg_world.game_world.infrastructure.world.stored_world_exception import (
    StoredWorldMismatchException,
    WorldSessionEndedException,
    WorldSessionStillOpenException,
)
from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs, StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import (
    MementoNotStorableException,
    StoredMementoUnreadableException,
)
from tests.game_world.application.world_store_contract import (
    BELL,
    ROPE,
    WORLD,
    WorldStoreContract,
    design_with_bell,
)
from tests.game_world.support.world_design_for_tests import compose_world, nouns, spot

_HASH = "hash-of-the-scenario"
_NOW = WorldTimePassing(WorldTick(3))


def _empty(path: Path | str, design: WorldDesign) -> SqliteWorldStore:
    SqliteWorldStore.create(
        path,
        world_id=WORLD,
        scenario="contract.yaml",
        scenario_hash=_HASH,
        design=design,
        random=SeedableRandomSource(1),
    ).close()
    return SqliteWorldStore.open(path, scenario_hash=_HASH, design=design, random=SeedableRandomSource(1))


def _created(path: Path | str, design: WorldDesign, *aggregates: AggregateWithMemento) -> SqliteWorldStore:
    store = _empty(path, design)
    store.start_world(aggregates)
    return store


class TestSqliteWorldStoreContract(WorldStoreContract):
    """SqliteWorldStore が、WorldStore の共通の約束を守ることを保証する。"""

    @pytest.fixture(autouse=True)
    def _directory(self, tmp_path: Path) -> None:
        self._path = tmp_path / "world.sqlite"

    def empty_store(self, design: WorldDesign) -> SqliteWorldStore:
        return _empty(self._path, design)


class TestSqliteWorldStoreKeysAtStart:
    """始まりの集約の行の key を、どの集約の種類についても決められることを保証する。"""

    def test_every_codec_kind_is_either_one_per_world_or_has_an_owner(self) -> None:
        """変換が登録されたすべての memento の型は、世界に 1 つの型か、持ち主の決まった型の、どちらか一方にだけ入っている。"""
        assert _ONE_PER_WORLD.isdisjoint(_OWNER_OF_MEMENTO)
        assert _ONE_PER_WORLD | set(_OWNER_OF_MEMENTO) == GAME_WORLD_CODECS.memento_types()


class TestSqliteWorldStoreOpening:
    """SqliteWorldStore.open が、開き直す DB のシナリオの中身と表の版を確かめることを保証する。"""

    def test_open_with_different_scenario_hash_raises(self, tmp_path: Path) -> None:
        """create のときと違うシナリオのハッシュで open すると StoredWorldMismatchException を投げる。"""
        path = tmp_path / "world.sqlite"
        _created(path, design_with_bell()).close()

        with pytest.raises(StoredWorldMismatchException):
            SqliteWorldStore.open(
                path, scenario_hash="another-hash", design=design_with_bell(), random=SeedableRandomSource(1)
            )

    def test_open_with_different_storage_version_raises(self, tmp_path: Path) -> None:
        """表の版が今のコードと違う DB を open すると StoredWorldMismatchException を投げる。"""
        path = tmp_path / "world.sqlite"
        _created(path, design_with_bell()).close()
        with sqlite3.connect(path) as connection:
            connection.execute("UPDATE world SET storage_version = ?", (STORAGE_VERSION + 1,))

        with pytest.raises(StoredWorldMismatchException):
            SqliteWorldStore.open(path, scenario_hash=_HASH, design=design_with_bell(), random=SeedableRandomSource(1))

    def test_create_on_file_already_holding_a_world_raises(self, tmp_path: Path) -> None:
        """すでに世界のある DB に create すると StoredWorldMismatchException を投げる。"""
        path = tmp_path / "world.sqlite"
        _created(path, design_with_bell()).close()

        with pytest.raises(StoredWorldMismatchException):
            SqliteWorldStore.create(
                path,
                world_id=WORLD,
                scenario="contract.yaml",
                scenario_hash=_HASH,
                design=design_with_bell(),
                random=SeedableRandomSource(1),
            )


class TestSqliteWorldSessionWriting:
    """SqliteWorldSession.commit が、範囲の中で変わった集約の行だけを書くことを保証する。"""

    def test_commit_does_not_write_aggregate_left_unchanged(self, tmp_path: Path) -> None:
        """引いただけで変えていない集約は、commit で UPDATE を出さない。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.facts().flags()
        statements: list[str] = []
        store._connection.set_trace_callback(statements.append)

        session.commit()

        assert [s for s in statements if s.startswith("UPDATE")] == []

    def test_commit_writes_aggregate_changed_in_scope(self, tmp_path: Path) -> None:
        """範囲の中で変えた集約は、commit で 1 回 UPDATE を出す。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, WorldTimePassing(WorldTick(3)))
        statements: list[str] = []
        store._connection.set_trace_callback(statements.append)

        session.commit()

        assert len([s for s in statements if s.startswith("UPDATE")]) == 1

    def test_unchanged_aggregate_is_not_turned_into_text(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """引いただけで変えていない集約は、行と比べるための文にも書き出さない。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.facts().flags()
        written: list[object] = []
        monkeypatch.setattr(AggregateCodecs, "stored", lambda codecs, memento: written.append(memento))

        session.commit()

        assert written == []

    def test_change_undone_after_an_earlier_part_was_written_reaches_the_row(self, tmp_path: Path) -> None:
        """旗を立てて区切り、同じ確定の中で下ろして始まりの値に戻すと、行は区切りで書いた値ではなく、下ろした値になる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags(WORLD, {BELL.flag_id: False}))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, _NOW)
        session.end_part()
        session.aggregates().flags().lower_flag(BELL, _NOW)
        session.commit()

        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is False

    def test_events_of_changes_that_cancel_out_are_committed_without_writing_the_row(self, tmp_path: Path) -> None:
        """旗を立ててから下ろし、中身が元に戻ったときは、UPDATE を出さずに、2 つのイベントだけを確定する。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags(WORLD, {BELL.flag_id: False}))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, _NOW)
        session.aggregates().flags().lower_flag(BELL, _NOW)
        statements: list[str] = []
        store._connection.set_trace_callback(statements.append)

        events = session.commit()

        assert [type(event) for event in events] == [WorldFlagRaisedEvent, WorldFlagLoweredEvent]
        assert [s for s in statements if s.startswith("UPDATE")] == []

    def test_item_brought_and_taken_out_in_separate_parts_leaves_no_row(self, tmp_path: Path) -> None:
        """品物を持ち込んで区切り、同じ確定の中で取り除くと、区切りで書いた品物の行は残らない。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), ItemSerialCounter.start(WORLD))
        session = store.session()
        item = session.aggregates().bring_item_into_world(ROPE, WorldTick(1))
        session.end_part()
        session.aggregates().take_item_out_of_world(item)
        session.commit()

        assert store._connection.execute("SELECT kind FROM world_state").fetchall() == [("item_serial_counter",)]

    def test_change_after_a_refused_attempt_apart_reaches_the_row(self, tmp_path: Path) -> None:
        """旗を立て、断られる小さな範囲の中で下ろして巻き戻ったあと、もう一度下ろすと、行は下ろした値になる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags(WORLD, {BELL.flag_id: False}))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, _NOW)

        def lower_then_fail() -> None:
            session.aggregates().flags().lower_flag(BELL, _NOW)
            raise LookupError("the attempt failed")

        with pytest.raises(LookupError, match="the attempt failed"):
            session.attempt_apart(lower_then_fail)
        assert session.facts().flags().is_raised(BELL) is True
        session.aggregates().flags().lower_flag(BELL, _NOW)
        session.commit()

        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is False


class TestSqliteWorldCommitInParts:
    """別接続から見える世界と、確定後の配布の区切りを確かめる。"""

    def test_first_delivered_part_already_sees_the_whole_commit(self, tmp_path: Path) -> None:
        """中間書き出しは別接続から見えず、最初の通知時には後半の変更も見える。"""
        path = tmp_path / "world.sqlite"
        design = compose_world(nouns(flags=[BELL], spots=[spot("cave")]))
        received: list[tuple[list[type[DomainEvent]], tuple[bool, bool]]] = []

        def read_world() -> tuple[bool, bool]:
            with closing(
                SqliteWorldStore.open(path, scenario_hash=_HASH, design=design, random=SeedableRandomSource(1))
            ) as reader:
                session = reader.session()
                try:
                    return session.facts().flags().is_raised(BELL), session.ending().has_ended()
                finally:
                    session.roll_back()

        class Receiver:
            def receive(self, events: tuple[DomainEvent, ...]) -> None:
                received.append(([type(event) for event in events], read_world()))

        def work(session: WorldSession) -> None:
            session.aggregates().flags().raise_flag(BELL, WorldTimePassing(WorldTick(3)))
            session.end_part()
            assert read_world() == (False, False)
            session.ending().end(WorldTick(3))

        distributor = CommittedEventsDistributor()
        distributor.register_receiver(Receiver())
        with closing(_created(path, design, WorldFlags.start(WORLD), WorldEnding.start(WORLD))) as writer:
            CommandScope(writer, distributor).run(work)

        assert received == [
            ([WorldFlagRaisedEvent], (True, True)),
            ([WorldEndedEvent], (True, True)),
        ]


class TestSqliteWorldSessionEnding:
    """確定か巻き戻しで終わった範囲は、続けて使えないことを保証する。"""

    def test_session_used_after_commit_raises(self, tmp_path: Path) -> None:
        """commit したあとの範囲から集約を引くと WorldSessionEndedException を投げる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.commit()

        with pytest.raises(WorldSessionEndedException):
            session.facts().flags()

    def test_session_rolled_back_cannot_commit(self, tmp_path: Path) -> None:
        """roll_back したあとの範囲で commit すると WorldSessionEndedException を投げる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.roll_back()

        with pytest.raises(WorldSessionEndedException):
            session.commit()


class TestSqliteWorldSessionFailingCommit:
    """commit が途中で失敗したとき、書きかけの行が残らず、次の範囲を始められることを保証する。"""

    def test_commit_failing_after_first_update_leaves_no_row_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """旗の行を書いたあと終わりの行で JSON にできずに止まると、例外が出て、次の範囲では旗が立っていない。"""
        store = _created(
            tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD), WorldEnding.start(WORLD)
        )
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, WorldTimePassing(WorldTick(3)))
        session.ending().end(WorldTick(3))
        stored = GAME_WORLD_CODECS.stored

        def stored_refusing_ending(memento: object) -> StoredMemento:
            if isinstance(memento, WorldEndingMemento):
                raise MementoNotStorableException("refused for the test")
            return stored(memento)

        monkeypatch.setattr(GAME_WORLD_CODECS, "stored", stored_refusing_ending)

        with pytest.raises(MementoNotStorableException):
            session.commit()
        monkeypatch.undo()

        assert store.session().facts().flags().is_raised(BELL) is False


class TestSqliteWorldStoreSessionsInTurn:
    """範囲は 1 つずつしか開けないことを保証する。"""

    def test_session_while_previous_is_open_raises(self, tmp_path: Path) -> None:
        """前の範囲を commit も roll_back もせずに次の範囲を始めると WorldSessionStillOpenException を投げる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        store.session()

        with pytest.raises(WorldSessionStillOpenException):
            store.session()

    def test_reading_while_a_session_is_open_raises_and_leaves_that_session_as_it_was(self, tmp_path: Path) -> None:
        """旗を立てた範囲が開いているあいだに read を呼ぶと、読まずに WorldSessionStillOpenException を投げる。開いていた範囲は巻き戻らず、そのまま確定できる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, WorldTimePassing(WorldTick(3)))

        with pytest.raises(WorldSessionStillOpenException):
            store.read(lambda facts: facts.flags().is_raised(BELL))
        session.commit()

        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is True

    def test_lots_drawn_while_reading_are_not_drawn_again(self, tmp_path: Path) -> None:
        """くじの続きは世界の行ではなく乱数の側にある。read の中で 1 つ引くと、次に引くのは同じ種の 2 つ目の値になる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        in_order = SeedableRandomSource(1)

        drawn = [store.read(lambda facts: facts.random().next_fraction()) for _ in range(2)]

        assert drawn == [in_order.next_fraction(), in_order.next_fraction()]


class TestSqliteWorldStoreStartingWhileSessionOpen:
    """範囲が開いているあいだは、始まりの集約を書けないことを保証する。"""

    def test_start_world_while_a_session_is_open_raises(self, tmp_path: Path) -> None:
        """範囲を開いたまま start_world を呼ぶと WorldSessionStillOpenException を投げる。"""
        store = _empty(tmp_path / "world.sqlite", design_with_bell())
        store.session()

        with pytest.raises(WorldSessionStillOpenException):
            store.start_world([WorldFlags.start(WORLD)])


class TestSqliteWorldStoreReadingUnchangedRows:
    """SqliteWorldStore が、行が変わらないあいだは memento を読み取り直さず、変わった行は必ず読み取り直すことを保証する。"""

    @pytest.fixture
    def rows_read(self, monkeypatch: pytest.MonkeyPatch) -> list[StoredMemento]:
        read: list[StoredMemento] = []
        original = AggregateCodecs.memento

        def recorded(codecs: AggregateCodecs, stored: StoredMemento, memento_type: type[object]) -> object:
            read.append(stored)
            return original(codecs, stored, memento_type)

        monkeypatch.setattr(AggregateCodecs, "memento", recorded)
        return read

    def test_unchanged_row_is_parsed_once(self, tmp_path: Path, rows_read: list[StoredMemento]) -> None:
        """同じ行を 3 回の範囲で続けて引いても、文から memento を読み取るのは最初の 1 回だけ。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))

        raised = [store.read(lambda facts: facts.flags().is_raised(BELL)) for _ in range(3)]

        assert raised == [False, False, False]
        assert len(rows_read) == 1

    def test_change_rolled_back_is_not_seen_by_the_next_scope(self, tmp_path: Path) -> None:
        """使い回すのは memento だけで集約は毎回作るので、範囲の中で旗を立てて巻き戻すと、次の範囲では下りている。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is False
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, _NOW)
        session.roll_back()

        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is False

    def test_row_changed_by_a_commit_is_parsed_again(self, tmp_path: Path, rows_read: list[StoredMemento]) -> None:
        """確定で行が変わると、次の範囲は新しい行を読み取り直し、変わったあとの中身を見る。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        session = store.session()
        session.aggregates().flags().raise_flag(BELL, _NOW)
        session.commit()

        assert store.read(lambda facts: facts.flags().is_raised(BELL)) is True
        assert len(rows_read) == 2

    def test_row_whose_version_changed_is_not_taken_for_the_one_read_before(self, tmp_path: Path) -> None:
        """文が同じでも形の版が違う行は、前に読んだものを使わず、読めない行として StoredMementoUnreadableException を投げる。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))
        store.read(lambda facts: facts.flags().is_raised(BELL))
        store._connection.execute("UPDATE world_state SET version = version + 1 WHERE kind = 'world_flags'")

        with pytest.raises(StoredMementoUnreadableException, match="version"):
            store.read(lambda facts: facts.flags().is_raised(BELL))

    def test_mementos_kept_do_not_outnumber_the_rows_of_the_world(self, tmp_path: Path) -> None:
        """品物を持ち込んで読み、世界から取り除くことを 5 回繰り返しても、持っている memento の数は世界の行の数を超えない。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), ItemSerialCounter.start(WORLD))
        for tick in range(5):
            session = store.session()
            item = session.aggregates().bring_item_into_world(ROPE, WorldTick(tick))
            session.commit()
            session = store.session()
            session.aggregates().take_item_out_of_world(item)
            session.commit()

        rows = store._connection.execute("SELECT COUNT(*) FROM world_state").fetchone()[0]
        assert (rows, len(store._last_read._by_row)) == (1, 1)

    def test_reading_from_another_thread_is_refused(self, tmp_path: Path) -> None:
        """接続を開いたスレッドの外から読むと sqlite3.ProgrammingError になるので、使い回す memento を 2 つのスレッドが同時に触ることは無い。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell(), WorldFlags.start(WORLD))

        with ThreadPoolExecutor(max_workers=1) as threads:
            reading = threads.submit(store.read, lambda facts: facts.flags().is_raised(BELL))

            with pytest.raises(sqlite3.ProgrammingError, match="thread"):
                reading.result()


class TestSqliteWorldStoreItemIdsAcrossReopening:
    """世界を開き直しても、品物の通し番号が続きから振られることを保証する。"""

    def test_item_brought_after_reopening_does_not_reuse_an_earlier_id(self, tmp_path: Path) -> None:
        """品物を持ち込んで確定し、DB を開き直してから持ち込んだ品物は、前に持ち込んだ品物と別の ID になる。"""
        path = tmp_path / "world.sqlite"
        store = _created(path, design_with_bell(), ItemSerialCounter.start(WORLD))
        session = store.session()
        earlier = session.aggregates().bring_item_into_world(ROPE, WorldTick(1))
        session.commit()
        store.close()
        reopened = SqliteWorldStore.open(
            path, scenario_hash=_HASH, design=design_with_bell(), random=SeedableRandomSource(1)
        )

        later = reopened.session().aggregates().bring_item_into_world(ROPE, WorldTick(2))

        assert later != earlier


class TestNamesKnownAfterReopening:
    """SqliteWorldStore が、人が知った名前を確定したあと、開き直しても読めることを保証する (#2384)。"""

    def test_name_learned_and_committed_is_known_after_reopening(self, tmp_path: Path) -> None:
        """誰も知らずに始まった alice が bob の名前を知って確定し、DB を開き直すと、alice は bob の名前を知っている。"""
        alice, bob = PersonId("alice"), PersonId("bob")
        path = tmp_path / "world.sqlite"
        store = _created(path, design_with_bell(), NamesKnownByPerson.start(alice, frozenset()))
        session = store.session()
        session.aggregates().names_known_by(alice).learn(bob)
        session.commit()
        store.close()

        reopened = SqliteWorldStore.open(
            path, scenario_hash=_HASH, design=design_with_bell(), random=SeedableRandomSource(1)
        )

        assert reopened.session().facts().names_known_by(alice).knows(bob)


class TestKeptRandomState:
    """SqliteWorldStore が、止めるときに残した乱数の状態を、開き直したあとも読めることを保証する (#2346)。"""

    def test_random_state_kept_before_closing_is_read_after_reopening(self, tmp_path: Path) -> None:
        """乱数の状態を残して閉じ、開き直すと、残した状態がそのまま読める。何も残さなければ None。"""
        path = tmp_path / "world.sqlite"
        store = _created(path, design_with_bell())
        assert store.random_state() is None
        store.keep_random_state("[3, [1, 2], null]")
        store.close()

        reopened = SqliteWorldStore.open(
            path, scenario_hash=_HASH, design=design_with_bell(), random=SeedableRandomSource(1)
        )

        assert reopened.random_state() == "[3, [1, 2], null]"

    def test_random_state_cannot_be_kept_while_a_session_is_open(self, tmp_path: Path) -> None:
        """範囲が開いているあいだに乱数の状態を残そうとすると、WorldSessionStillOpenException で断る。"""
        store = _created(tmp_path / "world.sqlite", design_with_bell())
        session = store.session()

        with pytest.raises(WorldSessionStillOpenException):
            store.keep_random_state("[]")
        session.roll_back()
