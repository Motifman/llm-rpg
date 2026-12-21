from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol, TypeVar

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.domain.action.refusal_code import NoRefusal, RefusalCode
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.people import PeopleRegister
from ai_rpg_world.game_world.domain.world_progress import WorldClock, WorldEnding
from ai_rpg_world.game_world.domain.world_records import LatestActions, ScenarioProgress

_Result = TypeVar("_Result")


class WorldChangedWhileReadingException(Exception):
    pass


class WorldSession(Protocol):
    def facts(self) -> WorldFacts: ...

    def aggregates(self) -> WorldAggregates: ...

    def clock(self) -> WorldClock: ...

    def ending(self) -> WorldEnding: ...

    def scenario_progress(self) -> ScenarioProgress: ...

    def latest_actions(self) -> LatestActions: ...

    def people_register(self) -> PeopleRegister: ...

    def attempt_apart(self, work: Callable[[], None]) -> RefusalCode | NoRefusal: ...

    def end_part(self) -> None:
        """ここまでに出たイベントを 1 つの部分として区切る。確定のあと、部分ごとに配る。"""
        ...

    def commit(self) -> tuple[DomainEvent, ...]: ...

    def commit_in_parts(self) -> tuple[tuple[DomainEvent, ...], ...]: ...

    def roll_back(self) -> None: ...


class AggregateWithMemento(Protocol):
    def memento(self) -> object: ...


class WorldStore(Protocol):
    def start_world(self, aggregates: Iterable[AggregateWithMemento]) -> None: ...

    def session(self) -> WorldSession: ...

    def read(self, work: Callable[[WorldFacts], _Result]) -> _Result:
        """何も書かずに終える。読むあいだに世界を変えていれば、黙って捨てずに WorldChangedWhileReadingException を投げる。"""
        ...
