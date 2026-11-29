from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar, cast, final

from ai_rpg_world.being.application.being_store import BeingSession, BeingStore
from ai_rpg_world.being.contract.errors import ContractViolation
from ai_rpg_world.being.domain.acquaintance import AcquaintanceRepository, AcquaintanceRoster, AcquaintanceRosterMemento
from ai_rpg_world.being.domain.being import Being, BeingMemento
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.being_repository import BeingRepository
from ai_rpg_world.being.domain.episode import Episode, EpisodeMemento, EpisodeRepository
from ai_rpg_world.being.domain.memo_book import MemoBook, MemoBookMemento, MemoBookRepository
from ai_rpg_world.being.domain.memory_turn import MemoryTurn, MemoryTurnMemento
from ai_rpg_world.being.domain.memory_turn_clock import MemoryTurnClock
from ai_rpg_world.being.domain.short_term_memory import (
    ShortTermMemory,
    ShortTermMemoryMemento,
    ShortTermMemoryRepository,
)
from ai_rpg_world.being.domain.visited_places import VisitedPlaces, VisitedPlacesMemento, VisitedPlacesRepository
from ai_rpg_world.being.infrastructure.persistence.being_codecs import BEING_CODECS
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingAlreadyStoredException,
    BeingDomainException,
    BeingNotFoundException,
    EpisodeConflictException,
    EpisodeNotFoundException,
)
from ai_rpg_world.eventing import AggregateRoot, DomainEvent
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

STORAGE_VERSION = 1

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS being_storage (
        storage_version INTEGER NOT NULL,
        checkpoint TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS being_state (
        kind TEXT NOT NULL,
        being_id TEXT NOT NULL,
        key TEXT NOT NULL,
        version INTEGER NOT NULL,
        state TEXT NOT NULL,
        PRIMARY KEY (kind, being_id, key)
    )""",
)

_Memento = TypeVar("_Memento")
_Aggregate = TypeVar("_Aggregate", bound=AggregateRoot[Any])
_Key = tuple[str, str, str]


class StoredBeingsMismatchException(Exception):
    pass


class BeingSessionStillOpenException(Exception):
    pass


class BeingSessionEndedException(Exception):
    pass


def _connected(path: Path | str) -> sqlite3.Connection:
    connection = sqlite3.connect(path, isolation_level=None)
    for statement in _SCHEMA:
        connection.execute(statement)
    return connection


@final
class SqliteBeingStore(BeingStore):
    """接続は本線の 1 本だけ。裏のスレッドは LLM を呼ぶだけで、記憶に触れないため (persistence.md)。"""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    @classmethod
    def create(cls, path: Path | str) -> SqliteBeingStore:
        connection = _connected(path)
        if connection.execute("SELECT COUNT(*) FROM being_storage").fetchone()[0] != 0:
            connection.close()
            raise StoredBeingsMismatchException(f"{path} already holds beings")
        connection.execute(
            "INSERT INTO being_storage (storage_version, checkpoint) VALUES (?, NULL)", (STORAGE_VERSION,)
        )
        return cls(connection)

    @classmethod
    def open(cls, path: Path | str) -> SqliteBeingStore:
        connection = _connected(path)
        rows = connection.execute("SELECT storage_version FROM being_storage").fetchall()
        if len(rows) != 1 or rows[0][0] != STORAGE_VERSION:
            connection.close()
            found = "no storage row" if not rows else f"storage version {[row[0] for row in rows]}"
            raise StoredBeingsMismatchException(f"{path} has {found}, but this code reads version {STORAGE_VERSION}")
        return cls(connection)

    def add_being(self, being: Being) -> None:
        self._require_no_session()
        stored = BEING_CODECS.stored(being.memento())
        try:
            self._connection.execute(
                "INSERT INTO being_state (kind, being_id, key, version, state) VALUES (?, ?, ?, ?, ?)",
                (stored.kind, being.being_id.value, being.being_id.value, stored.version, stored.state),
            )
        except sqlite3.IntegrityError as error:
            raise BeingAlreadyStoredException(f"Being({being.being_id}) is already stored") from error

    def session(self) -> SqliteBeingSession:
        self._require_no_session()
        return SqliteBeingSession(self._connection)

    def mark_checkpoint(self, label: str) -> None:
        self._require_no_session()
        self._connection.execute("UPDATE being_storage SET checkpoint = ?", (label,))

    def checkpoint(self) -> str | None:
        row = self._connection.execute("SELECT checkpoint FROM being_storage").fetchone()
        return cast("str | None", row[0])

    def being_ids(self) -> frozenset[BeingId]:
        self._require_no_session()
        rows = self._connection.execute(
            "SELECT being_id FROM being_state WHERE kind = ?", (BEING_CODECS.kind_of(BeingMemento),)
        )
        return frozenset(BeingId(being_id) for (being_id,) in rows)

    def close(self) -> None:
        self._connection.close()

    def _require_no_session(self) -> None:
        if self._connection.in_transaction:
            raise BeingSessionStillOpenException("the previous session was neither committed nor rolled back")


@final
@dataclass
class _Held:
    aggregate: Any
    read_state: str
    stored_before: bool


@final
class SqliteBeingSession(BeingSession):
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._held: dict[_Key, _Held] = {}
        self._removed: set[_Key] = set()
        self._in_scope = True
        connection.execute("BEGIN")

    def beings(self) -> BeingRepository:
        return _SessionBeings(self)

    def short_term_memories(self) -> ShortTermMemoryRepository:
        return _SessionShortTermMemories(self)

    def episodes(self) -> EpisodeRepository:
        return _SessionEpisodes(self)

    def memo_books(self) -> MemoBookRepository:
        return _SessionMemoBooks(self)

    def acquaintances(self) -> AcquaintanceRepository:
        return _SessionAcquaintances(self)

    def visited_places(self) -> VisitedPlacesRepository:
        return _SessionVisitedPlaces(self)

    def memory_turns(self) -> MemoryTurnClock:
        return _SessionMemoryTurns(self)

    def commit(self) -> tuple[DomainEvent, ...]:
        self._require_in_scope()
        self._in_scope = False
        try:
            self._write_held()
            self._connection.execute("COMMIT")
        except BaseException:
            if self._connection.in_transaction:
                self._connection.execute("ROLLBACK")
            raise
        events: list[DomainEvent] = []
        for held in self._held.values():
            events.extend(held.aggregate.get_events())
            held.aggregate.clear_events()
        self._held.clear()
        return tuple(sorted(events, key=lambda event: event.sequence))

    def roll_back(self) -> None:
        self._require_in_scope()
        self._in_scope = False
        self._connection.execute("ROLLBACK")
        self._held.clear()
        self._removed.clear()

    def held(
        self,
        memento_type: type[_Memento],
        being_id: BeingId,
        key: str,
        from_memento: Callable[[_Memento], _Aggregate],
        absent: Callable[[], _Aggregate] | None,
    ) -> _Aggregate:
        self._require_in_scope()
        full_key = (BEING_CODECS.kind_of(memento_type), being_id.value, key)
        held = self._held.get(full_key)
        if held is not None:
            return cast(_Aggregate, held.aggregate)
        row = None if full_key in self._removed else self._row(full_key)
        if row is None:
            if absent is None:
                raise BeingNotFoundException(f"no {full_key[0]} {key} for {being_id}")
            aggregate = absent()
            self._held[full_key] = _Held(aggregate, BEING_CODECS.stored(cast(Any, aggregate).memento()).state, False)
            return aggregate
        aggregate = self._from_row(full_key, row, memento_type, from_memento)
        self._held[full_key] = _Held(aggregate, row[1], True)
        return aggregate

    def exists(self, memento_type: type, being_id: BeingId, key: str) -> bool:
        self._require_in_scope()
        full_key = (BEING_CODECS.kind_of(memento_type), being_id.value, key)
        if full_key in self._held:
            return True
        return full_key not in self._removed and self._row(full_key) is not None

    def hold(self, memento_type: type, being_id: BeingId, key: str, aggregate: AggregateRoot[Any]) -> None:
        self._require_in_scope()
        full_key = (BEING_CODECS.kind_of(memento_type), being_id.value, key)
        held = self._held.get(full_key)
        if held is not None:
            held.aggregate = aggregate
            return
        row = None if full_key in self._removed else self._row(full_key)
        self._held[full_key] = _Held(aggregate, "" if row is None else row[1], row is not None)

    def remove(self, memento_type: type, being_id: BeingId, key: str) -> None:
        self._require_in_scope()
        full_key = (BEING_CODECS.kind_of(memento_type), being_id.value, key)
        self._held.pop(full_key, None)
        self._removed.add(full_key)

    def keys_of(self, memento_type: type, being_id: BeingId) -> list[str]:
        self._require_in_scope()
        kind = BEING_CODECS.kind_of(memento_type)
        stored = [
            key
            for (key,) in self._connection.execute(
                "SELECT key FROM being_state WHERE kind = ? AND being_id = ? ORDER BY rowid", (kind, being_id.value)
            )
            if (kind, being_id.value, key) not in self._removed
        ]
        brought = [
            key
            for (held_kind, held_being, key), held in self._held.items()
            if held_kind == kind and held_being == being_id.value and not held.stored_before and key not in stored
        ]
        return stored + brought

    def _row(self, full_key: _Key) -> tuple[int, str] | None:
        row = self._connection.execute(
            "SELECT version, state FROM being_state WHERE kind = ? AND being_id = ? AND key = ?", full_key
        ).fetchone()
        return None if row is None else (row[0], row[1])

    def _from_row(
        self,
        full_key: _Key,
        row: tuple[int, str],
        memento_type: type[_Memento],
        from_memento: Callable[[_Memento], _Aggregate],
    ) -> _Aggregate:
        memento = BEING_CODECS.memento(StoredMemento(full_key[0], row[0], row[1]), memento_type)
        # 行を読む段階では見えない、集約の中での食い違い (知り合いの重なりなど) も、壊れた行として止める
        try:
            return from_memento(memento)
        except (BeingDomainException, ContractViolation) as error:
            raise StoredMementoUnreadableException(
                f"a {full_key[0]} row of {full_key[1]} cannot be made into an aggregate: {type(error).__name__}: {error}"
            ) from error

    def _write_held(self) -> None:
        for kind, being_id, key in self._removed:
            self._connection.execute(
                "DELETE FROM being_state WHERE kind = ? AND being_id = ? AND key = ?", (kind, being_id, key)
            )
        for (kind, being_id, key), held in self._held.items():
            stored = BEING_CODECS.stored(held.aggregate.memento())
            if stored.state == held.read_state:
                continue
            if held.stored_before:
                self._connection.execute(
                    "UPDATE being_state SET version = ?, state = ? WHERE kind = ? AND being_id = ? AND key = ?",
                    (stored.version, stored.state, kind, being_id, key),
                )
            else:
                self._connection.execute(
                    "INSERT INTO being_state (kind, being_id, key, version, state) VALUES (?, ?, ?, ?, ?)",
                    (kind, being_id, key, stored.version, stored.state),
                )

    def _require_in_scope(self) -> None:
        if not self._in_scope:
            raise BeingSessionEndedException("this session has already been committed or rolled back")


@final
class _SessionBeings(BeingRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def get(self, being_id: BeingId) -> Being:
        return self._session.held(BeingMemento, being_id, being_id.value, Being.from_memento, None)

    def save(self, being: Being) -> None:
        self._session.hold(BeingMemento, being.being_id, being.being_id.value, being)

    def add_if_absent(self, being: Being) -> None:
        if not self._session.exists(BeingMemento, being.being_id, being.being_id.value):
            self._session.hold(BeingMemento, being.being_id, being.being_id.value, being)


@final
class _SessionShortTermMemories(ShortTermMemoryRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def get(self, being_id: BeingId) -> ShortTermMemory:
        return self._session.held(
            ShortTermMemoryMemento,
            being_id,
            being_id.value,
            ShortTermMemory.from_memento,
            lambda: ShortTermMemory.empty(being_id),
        )

    def save(self, memory: ShortTermMemory) -> None:
        self._session.hold(ShortTermMemoryMemento, memory.being_id, memory.being_id.value, memory)

    def replace_all_by_being(self, memory: ShortTermMemory) -> None:
        if memory.memento() == ShortTermMemory.empty(memory.being_id).memento():
            self._session.remove(ShortTermMemoryMemento, memory.being_id, memory.being_id.value)
            return
        self.save(memory)


@final
class _SessionMemoBooks(MemoBookRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def get(self, being_id: BeingId) -> MemoBook:
        return self._session.held(
            MemoBookMemento, being_id, being_id.value, MemoBook.from_memento, lambda: MemoBook.empty(being_id)
        )

    def save(self, book: MemoBook) -> None:
        self._session.hold(MemoBookMemento, book.being_id, book.being_id.value, book)

    def replace_all_by_being(self, book: MemoBook) -> None:
        if book.memento() == MemoBook.empty(book.being_id).memento():
            self._session.remove(MemoBookMemento, book.being_id, book.being_id.value)
            return
        self.save(book)


@final
class _SessionAcquaintances(AcquaintanceRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def get(self, being_id: BeingId) -> AcquaintanceRoster:
        return self._session.held(
            AcquaintanceRosterMemento,
            being_id,
            being_id.value,
            AcquaintanceRoster.from_memento,
            lambda: AcquaintanceRoster.empty(being_id),
        )

    def save(self, roster: AcquaintanceRoster) -> None:
        self._session.hold(AcquaintanceRosterMemento, roster.being_id, roster.being_id.value, roster)

    def replace_all_by_being(self, roster: AcquaintanceRoster) -> None:
        if roster.memento() == AcquaintanceRoster.empty(roster.being_id).memento():
            self._session.remove(AcquaintanceRosterMemento, roster.being_id, roster.being_id.value)
            return
        self.save(roster)


@final
class _SessionVisitedPlaces(VisitedPlacesRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def get(self, being_id: BeingId) -> VisitedPlaces:
        return self._session.held(
            VisitedPlacesMemento,
            being_id,
            being_id.value,
            VisitedPlaces.from_memento,
            lambda: VisitedPlaces.empty(being_id),
        )

    def save(self, places: VisitedPlaces) -> None:
        self._session.hold(VisitedPlacesMemento, places.being_id, places.being_id.value, places)

    def replace_all_by_being(self, places: VisitedPlaces) -> None:
        if places.memento() == VisitedPlaces.empty(places.being_id).memento():
            self._session.remove(VisitedPlacesMemento, places.being_id, places.being_id.value)
            return
        self.save(places)


@final
class _SessionMemoryTurns(MemoryTurnClock):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def current_turn(self, being_id: BeingId) -> int:
        return self._turn(being_id).turn

    def advance_turn(self, being_id: BeingId) -> int:
        turn = self._turn(being_id)
        turn.advance()
        return turn.turn

    def separate_turns_on_leaving(self, being_id: BeingId, *, written_in_episodes_until: int | None) -> None:
        self._turn(being_id).separate_on_leaving(written_in_episodes_until=written_in_episodes_until)

    def replace_all_by_being(self, being_id: BeingId, *, turn: int) -> None:
        restored = MemoryTurn(being_id, turn)
        if restored.turn == 0:
            self._session.remove(MemoryTurnMemento, being_id, being_id.value)
            return
        self._session.hold(MemoryTurnMemento, being_id, being_id.value, restored)

    def _turn(self, being_id: BeingId) -> MemoryTurn:
        return self._session.held(
            MemoryTurnMemento, being_id, being_id.value, MemoryTurn.from_memento, lambda: MemoryTurn.start(being_id)
        )


@final
class _SessionEpisodes(EpisodeRepository):
    def __init__(self, session: SqliteBeingSession) -> None:
        self._session = session

    def add(self, episode: Episode) -> None:
        existing = self.list_by_being(episode.being_id)
        if any(e.episode_id == episode.episode_id for e in existing):
            raise EpisodeConflictException(f"episode {episode.episode_id!r} is already in the memory")
        if any(e.handle == episode.handle for e in existing):
            raise EpisodeConflictException(f"handle {episode.handle!r} is already taken")
        self._session.hold(EpisodeMemento, episode.being_id, episode.episode_id, episode)

    def find_by_handle(self, being_id: BeingId, handle: str) -> Episode | None:
        for episode in self.list_by_being(being_id):
            if episode.handle == handle:
                return episode
        return None

    def list_by_being(self, being_id: BeingId) -> tuple[Episode, ...]:
        return tuple(
            self._session.held(EpisodeMemento, being_id, key, Episode.from_memento, None)
            for key in self._session.keys_of(EpisodeMemento, being_id)
        )

    def save(self, episode: Episode) -> None:
        if not self._session.exists(EpisodeMemento, episode.being_id, episode.episode_id):
            raise EpisodeNotFoundException(f"no episode {episode.episode_id!r} for {episode.being_id}")
        known = self._session.held(EpisodeMemento, episode.being_id, episode.episode_id, Episode.from_memento, None)
        if episode is not known and not episode.follows(known):
            raise EpisodeConflictException(f"{episode.episode_id!r} is not a later version of the saved episode")
        self._session.hold(EpisodeMemento, episode.being_id, episode.episode_id, episode)

    def replace_all_by_being(self, being_id: BeingId, episodes: Sequence[Episode]) -> None:
        strangers = sorted({e.being_id.value for e in episodes if e.being_id != being_id})
        if strangers:
            raise EpisodeConflictException(f"episodes of another being cannot be put under {being_id}: {strangers}")
        for field_name in ("episode_id", "handle"):
            values = [getattr(e, field_name) for e in episodes]
            if len(set(values)) != len(values):
                raise EpisodeConflictException(f"the same {field_name} appears twice")
        for key in self._session.keys_of(EpisodeMemento, being_id):
            self._session.remove(EpisodeMemento, being_id, key)
        for episode in episodes:
            self.add(episode)


__all__ = [
    "BeingSessionEndedException",
    "BeingSessionStillOpenException",
    "STORAGE_VERSION",
    "SqliteBeingStore",
    "SqliteBeingSession",
    "StoredBeingsMismatchException",
]
