from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, TypeVar, cast, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.application.world_store import (
    AggregateWithMemento,
    WorldChangedWhileReadingException,
    WorldSession,
    WorldStore,
)
from ai_rpg_world.game_world.domain.action.refusal_code import NoRefusal, RefusalCode
from ai_rpg_world.game_world.domain.condition.aggregate_readings import (
    GroundItemsReading,
    GroupDecisionReading,
    GroupMembershipReading,
    ItemReading,
    LatestActionsReading,
    MissedNoticesReading,
    MonsterReading,
    MonsterSpawnRecordsReading,
    NamesKnownReading,
    ObjectStateReading,
    PassageStatesReading,
    PeopleRegisterReading,
    PersonInventoryReading,
    PersonOutcomesReading,
    PersonVitalsReading,
    ScenarioProgressReading,
    SpotAtmospheresReading,
    SpotSearchProgressReading,
    WeatherReading,
    WhereaboutsReading,
    WorldClockReading,
    WorldEndingReading,
    WorldFlagsReading,
    WorldStageReading,
)
from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.object_and_item import ItemSpecDeclaration
from ai_rpg_world.game_world.domain.declaration.progress import GroupDecisionDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    DayNightDeclaration,
    NoDayNight,
    NoWeather,
    WeatherDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.exception.effect_exception import EffectBeginningNotMarkedException
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
from ai_rpg_world.game_world.domain.exception.world_contents_exception import (
    AggregateNotInWorldException,
    AggregateOwnedTwiceException,
    WorldAlreadyStartedException,
)
from ai_rpg_world.game_world.domain.monster import (
    Monster,
    MonsterMemento,
    MonsterSpawnRecords,
    MonsterSpawnRecordsMemento,
)
from ai_rpg_world.game_world.domain.objects_and_items import (
    GroundItems,
    GroundItemsMemento,
    Item,
    ItemMemento,
    ItemSerialCounter,
    ItemSerialCounterMemento,
    ObjectState,
    ObjectStateMemento,
    PersonInventory,
    PersonInventoryMemento,
    SpotSearchProgress,
    SpotSearchProgressMemento,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PeopleRegister, PeopleRegisterMemento
from ai_rpg_world.game_world.domain.people.names_known_by_person import NamesKnownByPerson, NamesKnownByPersonMemento
from ai_rpg_world.game_world.domain.person import (
    GroupMembership,
    GroupMembershipMemento,
    PersonOutcomes,
    PersonOutcomesMemento,
    PersonVitals,
    PersonVitalsMemento,
)
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.sound import NoMonsterListening, SoundsThisTick, SoundsThisTickMemento
from ai_rpg_world.game_world.domain.value_object import MonsterId, ObjectId, PersonId, SpotId, Ticks, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import (
    PassageStates,
    PassageStatesMemento,
    SpotAtmospheres,
    SpotAtmospheresMemento,
    Whereabouts,
    WhereaboutsMemento,
)
from ai_rpg_world.game_world.domain.world_progress import (
    GroupDecision,
    GroupDecisionMemento,
    Weather,
    WeatherMemento,
    WorldClock,
    WorldClockMemento,
    WorldEnding,
    WorldEndingMemento,
    WorldStage,
    WorldStageMemento,
)
from ai_rpg_world.game_world.domain.world_records import (
    LatestActions,
    LatestActionsMemento,
    MissedNotices,
    MissedNoticesMemento,
    ScenarioProgress,
    ScenarioProgressMemento,
    WorldFlags,
    WorldFlagsMemento,
)
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS
from ai_rpg_world.game_world.infrastructure.world.stored_world_exception import (
    StoredWorldMismatchException,
    WorldSessionEndedException,
    WorldSessionStillOpenException,
)
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento

STORAGE_VERSION = 6

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS world (
        world_id TEXT PRIMARY KEY,
        scenario TEXT NOT NULL,
        scenario_hash TEXT NOT NULL,
        storage_version INTEGER NOT NULL,
        random_state TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS world_state (
        kind TEXT NOT NULL,
        key TEXT NOT NULL,
        version INTEGER NOT NULL,
        state TEXT NOT NULL,
        PRIMARY KEY (kind, key)
    )""",
)

_Memento = TypeVar("_Memento")
_Aggregate = TypeVar("_Aggregate", bound=AggregateWithMemento)
_Result = TypeVar("_Result")


@final
@dataclass(frozen=True)
class _OpenedWorld:
    world_id: WorldId
    design: WorldDesign
    random: RandomSource
    declares_world_stages: bool

    @property
    def key(self) -> str:
        return self.world_id.value

    @classmethod
    def of(cls, world_id: WorldId, design: WorldDesign, random: RandomSource) -> _OpenedWorld:
        return cls(world_id, design, random, not isinstance(design.initial_world().stage, NoWorldStages))

    def with_nouns(
        self, from_memento: Callable[[_Memento, DeclaredNouns], _Aggregate]
    ) -> Callable[[_Memento], _Aggregate]:
        nouns = self.design.nouns
        return lambda memento: from_memento(memento, nouns)


@final
class SqliteWorldStore(WorldStore):
    def __init__(self, connection: sqlite3.Connection, world: _OpenedWorld, *, owns_connection: bool = True) -> None:
        self._connection = connection
        self._world = world
        self._owns_connection = owns_connection
        self._last_read = _LastReadMementos()

    @classmethod
    def create(
        cls,
        path: Path | str,
        *,
        world_id: WorldId,
        scenario: str,
        scenario_hash: str,
        design: WorldDesign,
        random: RandomSource,
    ) -> SqliteWorldStore:
        connection = connect_world_file(path)
        try:
            return cls._created_on(
                connection,
                world_id=world_id,
                scenario=scenario,
                scenario_hash=scenario_hash,
                design=design,
                random=random,
                owns_connection=True,
            )
        except StoredWorldMismatchException as mismatch:
            connection.close()
            raise StoredWorldMismatchException(f"{path}: {mismatch}") from mismatch

    @classmethod
    def create_on(
        cls,
        connection: sqlite3.Connection,
        *,
        world_id: WorldId,
        scenario: str,
        scenario_hash: str,
        design: WorldDesign,
        random: RandomSource,
    ) -> SqliteWorldStore:
        """渡された接続は閉じない。遊びの進行の保存先と 1 本の接続を分け合い、閉じるのは組み立ての役なので。"""
        return cls._created_on(
            connection,
            world_id=world_id,
            scenario=scenario,
            scenario_hash=scenario_hash,
            design=design,
            random=random,
            owns_connection=False,
        )

    @classmethod
    def _created_on(
        cls,
        connection: sqlite3.Connection,
        *,
        world_id: WorldId,
        scenario: str,
        scenario_hash: str,
        design: WorldDesign,
        random: RandomSource,
        owns_connection: bool,
    ) -> SqliteWorldStore:
        _with_schema(connection)
        if connection.execute("SELECT COUNT(*) FROM world").fetchone()[0] != 0:
            raise StoredWorldMismatchException("this file already holds a world")
        connection.execute(
            "INSERT INTO world (world_id, scenario, scenario_hash, storage_version) VALUES (?, ?, ?, ?)",
            (world_id.value, scenario, scenario_hash, STORAGE_VERSION),
        )
        return cls(connection, _OpenedWorld.of(world_id, design, random), owns_connection=owns_connection)

    @classmethod
    def open(
        cls, path: Path | str, *, scenario_hash: str, design: WorldDesign, random: RandomSource
    ) -> SqliteWorldStore:
        connection = connect_world_file(path)
        try:
            return cls._opened_on(
                connection, scenario_hash=scenario_hash, design=design, random=random, owns_connection=True
            )
        except StoredWorldMismatchException as mismatch:
            connection.close()
            raise StoredWorldMismatchException(f"{path}: {mismatch}") from mismatch

    @classmethod
    def open_on(
        cls, connection: sqlite3.Connection, *, scenario_hash: str, design: WorldDesign, random: RandomSource
    ) -> SqliteWorldStore:
        """渡された接続は閉じない。遊びの進行の保存先と 1 本の接続を分け合い、閉じるのは組み立ての役なので。"""
        return cls._opened_on(
            connection, scenario_hash=scenario_hash, design=design, random=random, owns_connection=False
        )

    @classmethod
    def _opened_on(
        cls,
        connection: sqlite3.Connection,
        *,
        scenario_hash: str,
        design: WorldDesign,
        random: RandomSource,
        owns_connection: bool,
    ) -> SqliteWorldStore:
        _with_schema(connection)
        rows = connection.execute("SELECT world_id, scenario_hash, storage_version FROM world").fetchall()
        if len(rows) != 1:
            raise StoredWorldMismatchException(f"this file holds {len(rows)} worlds, not 1")
        world_id, stored_hash, stored_version = rows[0]
        if stored_version != STORAGE_VERSION:
            raise StoredWorldMismatchException(
                f"this file was written in storage version {stored_version}, but this code reads {STORAGE_VERSION}"
            )
        if stored_hash != scenario_hash:
            raise StoredWorldMismatchException("this file was opened with a scenario whose content differs")
        return cls(connection, _OpenedWorld.of(WorldId(world_id), design, random), owns_connection=owns_connection)

    @property
    def world_id(self) -> WorldId:
        return self._world.world_id

    def start_world(self, aggregates: Iterable[AggregateWithMemento]) -> None:
        if self._connection.in_transaction:
            raise WorldSessionStillOpenException("a session is open while the world is being started")
        rows = [self._row_at_start(aggregate) for aggregate in aggregates]
        owners = [(kind, key) for kind, key, _, _ in rows]
        if len(set(owners)) != len(owners):
            raise AggregateOwnedTwiceException(f"one owner has two aggregates of a kind among {sorted(owners)}")
        self._connection.execute("BEGIN")
        try:
            if self._connection.execute("SELECT COUNT(*) FROM world_state").fetchone()[0] != 0:
                raise WorldAlreadyStartedException(f"world {self._world.key} already holds aggregates")
            self._connection.executemany(
                "INSERT INTO world_state (kind, key, version, state) VALUES (?, ?, ?, ?)", rows
            )
            self._connection.execute("COMMIT")
        except BaseException:
            self._connection.execute("ROLLBACK")
            raise

    def _row_at_start(self, aggregate: AggregateWithMemento) -> tuple[str, str, int, str]:
        memento = aggregate.memento()
        stored = GAME_WORLD_CODECS.stored(memento)
        if type(memento) in _ONE_PER_WORLD:
            return (stored.kind, self._world.key, stored.version, stored.state)
        return (stored.kind, _OWNER_OF_MEMENTO[type(memento)](memento), stored.version, stored.state)

    def session(self) -> SqliteWorldSession:
        if self._connection.in_transaction:
            raise WorldSessionStillOpenException("the previous session was neither committed nor rolled back")
        return SqliteWorldSession(self._connection, self._world, self._last_read)

    def read(self, work: Callable[[WorldFacts], _Result]) -> _Result:
        session = self.session()
        try:
            result = work(session.facts())
            session.require_nothing_changed()
        finally:
            session.roll_back()
        return result

    def keep_random_state(self, state: str) -> None:
        if self._connection.in_transaction:
            raise WorldSessionStillOpenException("a session is open while the random state is being kept")
        self._connection.execute("UPDATE world SET random_state = ?", (state,))

    def random_state(self) -> str | None:
        row = self._connection.execute("SELECT random_state FROM world").fetchone()
        return cast("str | None", row[0])

    def close(self) -> None:
        if self._owns_connection:
            self._connection.close()


_OWNER_OF_MEMENTO: dict[type, Callable[[Any], str]] = {
    PersonVitalsMemento: lambda memento: memento.person.value,
    PersonInventoryMemento: lambda memento: memento.person_id.value,
    MissedNoticesMemento: lambda memento: memento.person.value,
    NamesKnownByPersonMemento: lambda memento: memento.person.value,
    ItemMemento: lambda memento: memento.item_id.value,
    ObjectStateMemento: lambda memento: memento.object_id.value,
    GroundItemsMemento: lambda memento: memento.spot_id.value,
    SpotSearchProgressMemento: lambda memento: memento.spot_id.value,
    GroupDecisionMemento: lambda memento: memento.decision_id.value,
    MonsterMemento: lambda memento: memento.monster_id.value,
}

_ONE_PER_WORLD: frozenset[type] = frozenset(
    {
        WorldClockMemento,
        WorldEndingMemento,
        ScenarioProgressMemento,
        LatestActionsMemento,
        PeopleRegisterMemento,
        WorldFlagsMemento,
        WhereaboutsMemento,
        PassageStatesMemento,
        SpotAtmospheresMemento,
        PersonOutcomesMemento,
        GroupMembershipMemento,
        WeatherMemento,
        WorldStageMemento,
        ItemSerialCounterMemento,
        MonsterSpawnRecordsMemento,
        SoundsThisTickMemento,
    }
)


def connect_world_file(path: Path | str) -> sqlite3.Connection:
    """トランザクションは保存先が BEGIN と COMMIT で区切るので、sqlite3 の自動の区切りを切る。"""
    return sqlite3.connect(path, isolation_level=None)


def _with_schema(connection: sqlite3.Connection) -> sqlite3.Connection:
    if connection.isolation_level is not None:
        raise ValueError("the world store needs a connection opened by connect_world_file")
    for statement in _SCHEMA:
        connection.execute(statement)
    return connection


@final
@dataclass
class _HeldAggregate:
    aggregate: AggregateWithMemento
    read_state: str | None
    read_memento: object = None

    def has_changed(self) -> bool:
        if isinstance(self.aggregate, AggregateRoot) and self.aggregate.get_events():
            return True
        memento = self.aggregate.memento()
        # 書き出して比べるのは遅いので、値が違うときにだけ、確定が書くかどうかと同じ比べ方で確かめる
        return memento != self.read_memento and GAME_WORLD_CODECS.stored(memento).state != self.read_state


@final
class _LastReadMementos:
    def __init__(self) -> None:
        self._by_row: dict[tuple[str, str], tuple[StoredMemento, object]] = {}

    def memento(self, key: str, stored: StoredMemento, memento_type: type[_Memento]) -> _Memento:
        last = self._by_row.get((stored.kind, key))
        if last is not None and last[0] == stored:
            return cast(_Memento, last[1])
        memento = GAME_WORLD_CODECS.memento(stored, memento_type)
        self._by_row[(stored.kind, key)] = (stored, memento)
        return memento

    def forget(self, kind: str, key: str) -> None:
        self._by_row.pop((kind, key), None)


@final
class SqliteWorldSession(WorldSession):
    def __init__(self, connection: sqlite3.Connection, world: _OpenedWorld, last_read: _LastReadMementos) -> None:
        self._connection = connection
        self._world = world
        self._last_read = last_read
        self._held: dict[tuple[str, str], _HeldAggregate] = {}
        self._taken_out: dict[tuple[str, str], AggregateWithMemento] = {}
        self._written_events: list[DomainEvent] = []
        self._part_ends: list[int] = []
        self._in_scope = True
        connection.execute("BEGIN")

    def facts(self) -> WorldFacts:
        return _SqliteWorldFacts(self, _SqliteWorldAggregates(self, self._world), self._world)

    def aggregates(self) -> WorldAggregates:
        return _SqliteWorldAggregates(self, self._world)

    def clock(self) -> WorldClock:
        return self.held_aggregate(WorldClockMemento, self._world.key, WorldClock.from_memento)

    def ending(self) -> WorldEnding:
        return self.held_aggregate(WorldEndingMemento, self._world.key, WorldEnding.from_memento)

    def scenario_progress(self) -> ScenarioProgress:
        return self.held_aggregate(ScenarioProgressMemento, self._world.key, ScenarioProgress.from_memento)

    def latest_actions(self) -> LatestActions:
        return self.held_aggregate(LatestActionsMemento, self._world.key, LatestActions.from_memento)

    def people_register(self) -> PeopleRegister:
        return self.held_aggregate(
            PeopleRegisterMemento, self._world.key, self._world.with_nouns(PeopleRegister.from_memento)
        )

    def attempt_apart(self, work: Callable[[], None]) -> RefusalCode | NoRefusal:
        self._require_in_scope()
        self._write_held()
        events_before = len(self._written_events)
        part_ends_before = len(self._part_ends)
        self._connection.execute("SAVEPOINT apart")
        try:
            work()
        except BaseException as failure:
            self._connection.execute("ROLLBACK TO apart")
            self._connection.execute("RELEASE apart")
            self._held.clear()
            self._taken_out.clear()
            del self._written_events[events_before:]
            del self._part_ends[part_ends_before:]
            if isinstance(failure, WorldRefusal):
                return RefusalCode.of(failure)
            raise
        self._connection.execute("RELEASE apart")
        return NoRefusal()

    def events_so_far(self) -> tuple[DomainEvent, ...]:
        waiting = (
            event
            for held in self._held.values()
            if isinstance(held.aggregate, AggregateRoot)
            for event in held.aggregate.get_events()
        )
        return (*self._written_events, *waiting)

    def end_part(self) -> None:
        self._require_in_scope()
        self._write_held()
        self._part_ends.append(len(self._written_events))

    def commit(self) -> tuple[DomainEvent, ...]:
        return tuple(event for part in self.commit_in_parts() for event in part)

    def commit_in_parts(self) -> tuple[tuple[DomainEvent, ...], ...]:
        self._require_in_scope()
        self._in_scope = False
        try:
            self._write_held()
            self._connection.execute("COMMIT")
        except BaseException:
            if self._connection.in_transaction:
                self._connection.execute("ROLLBACK")
            raise
        bounds = [0, *self._part_ends, len(self._written_events)]
        parts = tuple(
            tuple(sorted(self._written_events[start:end], key=lambda event: event.sequence))
            for start, end in pairwise(bounds)
            if end > start
        )
        self._held.clear()
        self._written_events.clear()
        self._part_ends.clear()
        return parts

    def roll_back(self) -> None:
        self._require_in_scope()
        self._in_scope = False
        self._connection.execute("ROLLBACK")
        self._held.clear()
        self._taken_out.clear()
        self._written_events.clear()
        self._part_ends.clear()

    def require_nothing_changed(self) -> None:
        self._require_in_scope()
        changed = sorted(f"{kind} {key}" for (kind, key), held in self._held.items() if held.has_changed())
        if changed:
            raise WorldChangedWhileReadingException(f"reading the world changed {', '.join(changed)}")

    def _write_held(self) -> None:
        for (kind, key), held in self._held.items():
            stored = GAME_WORLD_CODECS.stored(held.aggregate.memento())
            if stored.state == held.read_state:
                continue
            if held.read_state is None:
                self._connection.execute(
                    "INSERT INTO world_state (kind, key, version, state) VALUES (?, ?, ?, ?)",
                    (kind, key, stored.version, stored.state),
                )
            else:
                self._connection.execute(
                    "UPDATE world_state SET version = ?, state = ? WHERE kind = ? AND key = ?",
                    (stored.version, stored.state, kind, key),
                )
            held.read_state = stored.state
        for kind, key in self._taken_out:
            self._connection.execute("DELETE FROM world_state WHERE kind = ? AND key = ?", (kind, key))
            self._last_read.forget(kind, key)
        aggregates = [held.aggregate for held in self._held.values()] + list(self._taken_out.values())
        for emitter in (aggregate for aggregate in aggregates if isinstance(aggregate, AggregateRoot)):
            self._written_events.extend(emitter.get_events())
            emitter.clear_events()
        self._taken_out.clear()

    def held_aggregate(
        self, memento_type: type[_Memento], key: str, from_memento: Callable[[_Memento], _Aggregate]
    ) -> _Aggregate:
        self._require_in_scope()
        kind = GAME_WORLD_CODECS.kind_of(memento_type)
        held = self._held.get((kind, key))
        if held is not None:
            return cast(_Aggregate, held.aggregate)
        if (kind, key) in self._taken_out:
            raise AggregateNotInWorldException(f"{kind} {key} has left this world")
        row = self._connection.execute(
            "SELECT version, state FROM world_state WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
        if row is None:
            raise AggregateNotInWorldException(f"this world holds no {kind} for {key}")
        version, state = row
        memento = self._last_read.memento(key, StoredMemento(kind, version, state), memento_type)
        aggregate = from_memento(memento)
        self._held[(kind, key)] = _HeldAggregate(aggregate, state, memento)
        return aggregate

    def bring_into_world(self, memento_type: type, key: str, aggregate: AggregateWithMemento) -> None:
        self._require_in_scope()
        self._held[(GAME_WORLD_CODECS.kind_of(memento_type), key)] = _HeldAggregate(aggregate, None)

    def take_out_of_world(self, memento_type: type, key: str) -> None:
        self._require_in_scope()
        held_key = (GAME_WORLD_CODECS.kind_of(memento_type), key)
        self._taken_out[held_key] = self._held.pop(held_key).aggregate

    def _require_in_scope(self) -> None:
        if not self._in_scope:
            raise WorldSessionEndedException("this session has already been committed or rolled back")


@final
class _SqliteWorldFacts(WorldFacts):
    def __init__(
        self,
        session: SqliteWorldSession,
        aggregates: _SqliteWorldAggregates,
        world: _OpenedWorld,
        waits_are_over: bool = False,
    ) -> None:
        self._session = session
        self._aggregates = aggregates
        self._world = world
        self._waits_are_over = waits_are_over

    def now(self) -> WorldTick:
        return self._session.clock().now()

    def ticks_to_wait(self, declared: Ticks) -> Ticks:
        return Ticks(0) if self._waits_are_over else declared

    def as_if_waits_were_over(self) -> WorldFacts:
        return _SqliteWorldFacts(self._session, self._aggregates, self._world, waits_are_over=True)

    def rules(self) -> WorldRules:
        return self._world.design.world_rules

    def day_night(self) -> DayNightDeclaration | NoDayNight:
        return self._world.design.day_night

    def weather_declaration(self) -> WeatherDeclaration | NoWeather:
        return self._world.design.weather

    def nouns(self) -> DeclaredNouns:
        return self._world.design.nouns

    def random(self) -> RandomSource:
        return self._world.random

    def people(self) -> tuple[PersonId, ...]:
        return tuple(character.person_id for character in self._world.design.nouns.all_characters())

    def people_register(self) -> PeopleRegisterReading:
        return self._session.people_register()

    def whereabouts(self) -> WhereaboutsReading:
        return self._aggregates.whereabouts()

    def passages(self) -> PassageStatesReading:
        return self._aggregates.passages()

    def atmospheres(self) -> SpotAtmospheresReading:
        return self._aggregates.atmospheres()

    def outcomes(self) -> PersonOutcomesReading:
        return self._aggregates.outcomes()

    def membership(self) -> GroupMembershipReading:
        return self._aggregates.membership()

    def clock(self) -> WorldClockReading:
        return self._session.clock()

    def ending(self) -> WorldEndingReading:
        return self._session.ending()

    def weather(self) -> WeatherReading | NoWeather:
        if isinstance(self._world.design.weather, NoWeather):
            return NoWeather()
        return self._aggregates.weather()

    def world_stage(self) -> WorldStageReading | NoWorldStages:
        if not self._world.declares_world_stages:
            return NoWorldStages()
        return self._aggregates.world_stage()

    def flags(self) -> WorldFlagsReading:
        return self._aggregates.flags()

    def scenario_progress(self) -> ScenarioProgressReading:
        return self._session.scenario_progress()

    def latest_actions(self) -> LatestActionsReading:
        return self._session.latest_actions()

    def vitals(self, person: PersonId) -> PersonVitalsReading:
        return self._aggregates.vitals(person)

    def inventory(self, person: PersonId) -> PersonInventoryReading:
        return self._aggregates.inventory(person)

    def item(self, item: ItemInstanceId) -> ItemReading:
        return self._aggregates.item(item)

    def object_state(self, obj: ObjectId) -> ObjectStateReading:
        return self._aggregates.object_state(obj)

    def ground_items(self, spot: SpotId) -> GroundItemsReading:
        return self._aggregates.ground_items(spot)

    def search_progress(self, spot: SpotId) -> SpotSearchProgressReading:
        return self._aggregates.search_progress(spot)

    def missed_notices(self, person: PersonId) -> MissedNoticesReading:
        return self._aggregates.missed_notices(person)

    def monster(self, monster: MonsterId) -> MonsterReading:
        return self._aggregates.monster(monster)

    def monster_spawn_records(self) -> MonsterSpawnRecordsReading:
        return self._aggregates.monster_spawn_records()

    def names_known_by(self, person: PersonId) -> NamesKnownReading:
        return self._aggregates.names_known_by(person)

    def group_decision(self, decision: GroupDecisionDeclaration) -> GroupDecisionReading:
        return self._aggregates.group_decision(decision)


@final
class _SqliteWorldAggregates(WorldAggregates):
    def __init__(self, session: SqliteWorldSession, world: _OpenedWorld, effect_began_after: int | None = None) -> None:
        self._session = session
        self._world = world
        self._effect_began_after = effect_began_after

    def flags(self) -> WorldFlags:
        return self._session.held_aggregate(WorldFlagsMemento, self._world.key, WorldFlags.from_memento)

    def passages(self) -> PassageStates:
        return self._session.held_aggregate(
            PassageStatesMemento, self._world.key, self._world.with_nouns(PassageStates.from_memento)
        )

    def atmospheres(self) -> SpotAtmospheres:
        return self._session.held_aggregate(
            SpotAtmospheresMemento, self._world.key, self._world.with_nouns(SpotAtmospheres.from_memento)
        )

    def whereabouts(self) -> Whereabouts:
        return self._session.held_aggregate(
            WhereaboutsMemento, self._world.key, self._world.with_nouns(Whereabouts.from_memento)
        )

    def outcomes(self) -> PersonOutcomes:
        return self._session.held_aggregate(
            PersonOutcomesMemento, self._world.key, self._world.with_nouns(PersonOutcomes.from_memento)
        )

    def membership(self) -> GroupMembership:
        return self._session.held_aggregate(
            GroupMembershipMemento, self._world.key, self._world.with_nouns(GroupMembership.from_memento)
        )

    def scenario_progress(self) -> ScenarioProgress:
        return self._session.scenario_progress()

    def world_stage(self) -> WorldStage:
        if not self._world.declares_world_stages:
            raise AggregateNotInWorldException("this world declares no world stages")
        return self._session.held_aggregate(WorldStageMemento, self._world.key, WorldStage.from_memento)

    def weather(self) -> Weather:
        if isinstance(self._world.design.weather, NoWeather):
            raise AggregateNotInWorldException("this world declares no weather")
        return self._session.held_aggregate(WeatherMemento, self._world.key, Weather.from_memento)

    def vitals(self, person: PersonId) -> PersonVitals:
        return self._session.held_aggregate(
            PersonVitalsMemento, person.value, self._world.with_nouns(PersonVitals.from_memento)
        )

    def inventory(self, person: PersonId) -> PersonInventory:
        return self._session.held_aggregate(
            PersonInventoryMemento, person.value, self._world.with_nouns(PersonInventory.from_memento)
        )

    def item(self, item: ItemInstanceId) -> Item:
        return self._session.held_aggregate(ItemMemento, item.value, self._world.with_nouns(Item.from_memento))

    def object_state(self, obj: ObjectId) -> ObjectState:
        return self._session.held_aggregate(
            ObjectStateMemento, obj.value, self._world.with_nouns(ObjectState.from_memento)
        )

    def ground_items(self, spot: SpotId) -> GroundItems:
        return self._session.held_aggregate(
            GroundItemsMemento, spot.value, self._world.with_nouns(GroundItems.from_memento)
        )

    def search_progress(self, spot: SpotId) -> SpotSearchProgress:
        discoverables_here = self._world.design.discoverables_at(spot)
        return self._session.held_aggregate(
            SpotSearchProgressMemento,
            spot.value,
            lambda memento: SpotSearchProgress.from_memento(memento, discoverables_here),
        )

    def missed_notices(self, person: PersonId) -> MissedNotices:
        return self._session.held_aggregate(MissedNoticesMemento, person.value, MissedNotices.from_memento)

    def names_known_by(self, person: PersonId) -> NamesKnownByPerson:
        return self._session.held_aggregate(NamesKnownByPersonMemento, person.value, NamesKnownByPerson.from_memento)

    def group_decision(self, decision: GroupDecisionDeclaration) -> GroupDecision:
        return self._session.held_aggregate(
            GroupDecisionMemento, decision.decision_id.value, self._world.with_nouns(GroupDecision.from_memento)
        )

    def monster(self, monster: MonsterId) -> Monster:
        return self._session.held_aggregate(MonsterMemento, monster.value, self._world.with_nouns(Monster.from_memento))

    def monster_spawn_records(self) -> MonsterSpawnRecords:
        return self._session.held_aggregate(
            MonsterSpawnRecordsMemento, self._world.key, self._world.with_nouns(MonsterSpawnRecords.from_memento)
        )

    def sounds_heard_by_monsters(self) -> SoundsThisTick | NoMonsterListening:
        return SoundsThisTick.kept_in(
            self._world.design.nouns,
            lambda: self._session.held_aggregate(SoundsThisTickMemento, self._world.key, SoundsThisTick.from_memento),
        )

    def bring_item_into_world(self, spec: ItemSpecDeclaration, now: WorldTick) -> ItemInstanceId:
        counter = self._session.held_aggregate(
            ItemSerialCounterMemento, self._world.key, ItemSerialCounter.from_memento
        )
        item = counter.make_numbered_item(spec, now)
        self._session.bring_into_world(ItemMemento, item.item_id.value, item)
        return item.item_id

    def take_item_out_of_world(self, item: ItemInstanceId) -> None:
        self.item(item).leave_world()
        self._session.take_out_of_world(ItemMemento, item.value)

    def bring_monster_into_world(self, monster: Monster) -> None:
        self._session.bring_into_world(MonsterMemento, monster.monster_id.value, monster)

    def take_monster_out_of_world(self, monster: MonsterId) -> None:
        self._session.take_out_of_world(MonsterMemento, monster.value)

    def attempt_apart(self, work: Callable[[], None]) -> None:
        self._session.attempt_apart(work)

    def for_one_effect(self) -> WorldAggregates:
        return _SqliteWorldAggregates(self._session, self._world, effect_began_after=new_event_stamp()["sequence"])

    def events_in_this_effect(self) -> tuple[DomainEvent, ...]:
        began_after = self._effect_began_after
        if began_after is None:
            raise EffectBeginningNotMarkedException("a body effect was applied without WorldAggregates.for_one_effect")
        return tuple(event for event in self._session.events_so_far() if event.sequence > began_after)
