from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar, cast, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent
from ai_rpg_world.game_world.domain.value_object import WorldId
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException
from ai_rpg_world.play_session.application.play_state_store import PlayStateSession, PlayStateStore
from ai_rpg_world.play_session.domain.cast import Cast, CastMemento, CastRepository
from ai_rpg_world.play_session.domain.play_session_exception import (
    CastNotFoundException,
    TurnRoundsNotFoundException,
)
from ai_rpg_world.play_session.domain.turn_rounds import TurnRounds, TurnRoundsMemento, TurnRoundsRepository
from ai_rpg_world.play_session.infrastructure.persistence.play_session_codecs import (
    PLAY_SESSION_CODECS,
    READABLE_ERRORS,
)

STORAGE_VERSION = 1

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS play_storage (
        storage_version INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS play_state (
        kind TEXT NOT NULL,
        key TEXT NOT NULL,
        version INTEGER NOT NULL,
        state TEXT NOT NULL,
        PRIMARY KEY (kind, key)
    )""",
)

_Memento = TypeVar("_Memento")
_Aggregate = TypeVar("_Aggregate", bound=AggregateRoot[Any])
_Key = tuple[str, str]


class StoredPlayStateMismatchException(Exception):
    pass


class PlayStateSessionStillOpenException(Exception):
    pass


class PlayStateSessionEndedException(Exception):
    pass


class NoOpenTransactionException(Exception):
    pass


def _with_schema(connection: sqlite3.Connection) -> sqlite3.Connection:
    for statement in _SCHEMA:
        connection.execute(statement)
    return connection


@final
class SqlitePlayStateStore(PlayStateStore):
    """接続は世界の保存先と同じものを受け取り、閉じない。巡りと世界を同じファイルの 1 本の接続で確定するため (persistence.md)。"""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    @classmethod
    def create(cls, connection: sqlite3.Connection) -> SqlitePlayStateStore:
        _with_schema(connection)
        if connection.execute("SELECT COUNT(*) FROM play_storage").fetchone()[0] != 0:
            raise StoredPlayStateMismatchException("this file already holds play state")
        connection.execute("INSERT INTO play_storage (storage_version) VALUES (?)", (STORAGE_VERSION,))
        return cls(connection)

    @classmethod
    def open(cls, connection: sqlite3.Connection) -> SqlitePlayStateStore:
        _with_schema(connection)
        rows = connection.execute("SELECT storage_version FROM play_storage").fetchall()
        if len(rows) != 1 or rows[0][0] != STORAGE_VERSION:
            found = "no storage row" if not rows else f"storage version {[row[0] for row in rows]}"
            raise StoredPlayStateMismatchException(
                f"this file has {found}, but this code reads version {STORAGE_VERSION}"
            )
        return cls(connection)

    def session(self) -> SqlitePlayStateSession:
        if self._connection.in_transaction:
            raise PlayStateSessionStillOpenException("a session is still open on this connection")
        return SqlitePlayStateSession(self._connection, in_open_transaction=False)

    def session_in_open_transaction(self) -> SqlitePlayStateSession:
        if not self._connection.in_transaction:
            raise NoOpenTransactionException("no transaction is open on this connection to write in")
        return SqlitePlayStateSession(self._connection, in_open_transaction=True)


@final
@dataclass
class _Held:
    aggregate: Any
    read_state: str | None


@final
class SqlitePlayStateSession(PlayStateSession):
    def __init__(self, connection: sqlite3.Connection, *, in_open_transaction: bool) -> None:
        self._connection = connection
        self._held: dict[_Key, _Held] = {}
        self._in_scope = True
        self._in_open_transaction = in_open_transaction
        if not in_open_transaction:
            connection.execute("BEGIN")

    def casts(self) -> CastRepository:
        return _SessionCasts(self)

    def turn_rounds(self) -> TurnRoundsRepository:
        return _SessionTurnRounds(self)

    def commit(self) -> tuple[DomainEvent, ...]:
        self._require_in_scope()
        self._in_scope = False
        if self._in_open_transaction:
            self._write_held()
        else:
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
        if not self._in_open_transaction:
            self._connection.execute("ROLLBACK")
        self._held.clear()

    def held(
        self,
        memento_type: type[_Memento],
        key: str,
        from_memento: Callable[[_Memento], _Aggregate],
        not_found: Callable[[], Exception],
    ) -> _Aggregate:
        self._require_in_scope()
        full_key = (PLAY_SESSION_CODECS.kind_of(memento_type), key)
        held = self._held.get(full_key)
        if held is not None:
            return cast(_Aggregate, held.aggregate)
        row = self._connection.execute(
            "SELECT version, state FROM play_state WHERE kind = ? AND key = ?", full_key
        ).fetchone()
        if row is None:
            raise not_found()
        version, state = row
        memento = PLAY_SESSION_CODECS.memento(StoredMemento(full_key[0], version, state), memento_type)
        # 行を読む段階では見えない、集約の中での食い違い (終えた人が回る人にいない、など) も、壊れた行として止める
        try:
            aggregate = from_memento(memento)
        except READABLE_ERRORS as error:
            raise StoredMementoUnreadableException(
                f"a {full_key[0]} row of {key} cannot be made into an aggregate: {type(error).__name__}: {error}"
            ) from error
        self._held[full_key] = _Held(aggregate, state)
        return aggregate

    def hold(self, memento_type: type, key: str, aggregate: AggregateRoot[Any]) -> None:
        self._require_in_scope()
        full_key = (PLAY_SESSION_CODECS.kind_of(memento_type), key)
        held = self._held.get(full_key)
        if held is not None:
            held.aggregate = aggregate
            return
        row = self._connection.execute("SELECT state FROM play_state WHERE kind = ? AND key = ?", full_key).fetchone()
        self._held[full_key] = _Held(aggregate, None if row is None else row[0])

    def _write_held(self) -> None:
        for (kind, key), held in self._held.items():
            stored = PLAY_SESSION_CODECS.stored(held.aggregate.memento())
            if stored.state == held.read_state:
                continue
            self._connection.execute(
                "INSERT INTO play_state (kind, key, version, state) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (kind, key) DO UPDATE SET version = excluded.version, state = excluded.state",
                (kind, key, stored.version, stored.state),
            )
            held.read_state = stored.state

    def _require_in_scope(self) -> None:
        if not self._in_scope:
            raise PlayStateSessionEndedException("this session has already been committed or rolled back")


@final
class _SessionCasts(CastRepository):
    def __init__(self, session: SqlitePlayStateSession) -> None:
        self._session = session

    def get(self, world: WorldId) -> Cast:
        return self._session.held(
            CastMemento, world.value, Cast.from_memento, lambda: CastNotFoundException(f"no cast for {world.value}")
        )

    def save(self, cast: Cast) -> None:
        self._session.hold(CastMemento, cast.world.value, cast)


@final
class _SessionTurnRounds(TurnRoundsRepository):
    def __init__(self, session: SqlitePlayStateSession) -> None:
        self._session = session

    def get(self, world: WorldId) -> TurnRounds:
        return self._session.held(
            TurnRoundsMemento,
            world.value,
            TurnRounds.from_memento,
            lambda: TurnRoundsNotFoundException(f"no turn rounds for {world.value}"),
        )

    def save(self, rounds: TurnRounds) -> None:
        self._session.hold(TurnRoundsMemento, rounds.world.value, rounds)
