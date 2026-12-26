"""Being が訪れた場所と、歩いた道のつながりの記録 (#2267、#2752)。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.domain.being_exceptions import VisitedPlacesValidationException
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.eventing import AggregateRoot, DomainEvent


def _require_name(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise VisitedPlacesValidationException(f"{field_name} must be non-blank str")


@dataclass(frozen=True)
class VisitedPlace:
    """場所の名前は環境の中でだけ通じるので、環境の名前と組にする。"""

    environment_name: str
    place: str

    def __post_init__(self) -> None:
        _require_name(self.environment_name, "environment_name")
        _require_name(self.place, "place")


@final
@dataclass(frozen=True)
class WalkedPath:
    """2 つの場所のあいだを歩いたこと。向きは持たない。"""

    environment_name: str
    one_end: str
    other_end: str

    def __post_init__(self) -> None:
        _require_name(self.environment_name, "environment_name")
        _require_name(self.one_end, "one_end")
        _require_name(self.other_end, "other_end")
        if self.one_end == self.other_end:
            raise VisitedPlacesValidationException("a walked path must join two different places")

    def joins(self, environment_name: str, a: str, b: str) -> bool:
        return self.environment_name == environment_name and {self.one_end, self.other_end} == {a, b}


@final
@dataclass(frozen=True)
class VisitedPlacesMemento:
    being_id: BeingId
    places: tuple[VisitedPlace, ...]
    paths: tuple[WalkedPath, ...]
    last_place: VisitedPlace | None


class VisitedPlaces(AggregateRoot[DomainEvent]):
    def __init__(
        self,
        being_id: BeingId,
        places: tuple[VisitedPlace, ...] = (),
        paths: tuple[WalkedPath, ...] = (),
        last_place: VisitedPlace | None = None,
    ) -> None:
        super().__init__()
        if not isinstance(being_id, BeingId):
            raise VisitedPlacesValidationException("being_id must be BeingId")
        if not all(isinstance(p, VisitedPlace) for p in places) or len(set(places)) != len(places):
            raise VisitedPlacesValidationException("places must be distinct VisitedPlace items")
        if not all(isinstance(p, WalkedPath) for p in paths):
            raise VisitedPlacesValidationException("paths must be WalkedPath items")
        for index, path in enumerate(paths):
            if any(earlier.joins(path.environment_name, path.one_end, path.other_end) for earlier in paths[:index]):
                raise VisitedPlacesValidationException("the same two places are joined more than once")
            if not all(VisitedPlace(path.environment_name, end) in places for end in (path.one_end, path.other_end)):
                raise VisitedPlacesValidationException("a walked path must join visited places")
        if last_place is not None and last_place not in places:
            raise VisitedPlacesValidationException("last_place must be a visited place")
        self._being_id = being_id
        self._places = tuple(places)
        self._paths = tuple(paths)
        self._last_place = last_place

    @classmethod
    def empty(cls, being_id: BeingId) -> VisitedPlaces:
        return cls(being_id)

    @classmethod
    def from_memento(cls, memento: VisitedPlacesMemento) -> VisitedPlaces:
        return cls(memento.being_id, memento.places, memento.paths, memento.last_place)

    def memento(self) -> VisitedPlacesMemento:
        return VisitedPlacesMemento(
            being_id=self._being_id, places=self._places, paths=self._paths, last_place=self._last_place
        )

    @property
    def being_id(self) -> BeingId:
        return self._being_id

    @property
    def places(self) -> tuple[VisitedPlace, ...]:
        """訪れた順。"""
        return self._places

    @property
    def paths(self) -> tuple[WalkedPath, ...]:
        """歩いた順。"""
        return self._paths

    def visit(self, *, environment_name: str, place: str, ways_out: tuple[str, ...]) -> None:
        visited = VisitedPlace(environment_name=environment_name, place=place)
        came_by = self._path_walked_to(visited, ways_out)
        if visited not in self._places:
            self._places = (*self._places, visited)
        if came_by is not None:
            self._paths = (*self._paths, came_by)
        self._last_place = visited

    def has_visited(self, *, environment_name: str, place: str) -> bool:
        return VisitedPlace(environment_name=environment_name, place=place) in self._places

    def walked_routes_from(
        self, *, environment_name: str, place: str, ways_out: tuple[str, ...]
    ) -> tuple[tuple[str, ...], ...]:
        """今の場所から、歩いた道だけをたどって行き止まりまで行く道のりを、行き止まりごとに 1 つ返す。

        道のりに使わなかったつながりは、その 2 つの場所だけの道のりとして後ろに足す。輪になった道で、
        途中が通れなくなったときに、歩いたことのある別の道が分かるように。今の場所に着いた 1 本は、
        まだ記録の前でも数える。プロンプトは 1 手を選んで記録するより前に組むため。
        """
        here = VisitedPlace(environment_name=environment_name, place=place)
        came_by = self._path_walked_to(here, ways_out)
        paths = [p for p in self._paths if p.environment_name == environment_name]
        if came_by is not None:
            paths.append(came_by)
        rank = {p.place: index for index, p in enumerate(self._places) if p.environment_name == environment_name}
        return _routes_from(place, paths, lambda name: rank.get(name, len(rank)))

    def _path_walked_to(self, arrived: VisitedPlace, ways_out: tuple[str, ...]) -> WalkedPath | None:
        # 世界が接続先に出した場所から来たときだけ、歩いて来たとみなす。招集などで離れた場所へ移されたときに、無い道を作らないため
        last = self._last_place
        if last is None or last.environment_name != arrived.environment_name or last.place == arrived.place:
            return None
        if last.place not in ways_out:
            return None
        if any(p.joins(arrived.environment_name, last.place, arrived.place) for p in self._paths):
            return None
        return WalkedPath(environment_name=arrived.environment_name, one_end=last.place, other_end=arrived.place)


def _routes_from(start: str, paths: Iterable[WalkedPath], rank: Callable[[str], int]) -> tuple[tuple[str, ...], ...]:
    joined = list(paths)
    neighbours: dict[str, list[str]] = {}
    for path in joined:
        neighbours.setdefault(path.one_end, []).append(path.other_end)
        neighbours.setdefault(path.other_end, []).append(path.one_end)
    parent: dict[str, str | None] = {start: None}
    queue = deque([start])
    while queue:
        name = queue.popleft()
        for near in sorted(neighbours.get(name, ()), key=rank):
            if near not in parent:
                parent[near] = name
                queue.append(near)
    has_child = {above for above in parent.values() if above is not None}
    ends = sorted((name for name in parent if name != start and name not in has_child), key=rank)
    routes = [_route_to(end, parent) for end in ends]
    unused = [
        (path.one_end, path.other_end)
        for path in joined
        if path.one_end in parent
        and parent.get(path.one_end) != path.other_end
        and parent.get(path.other_end) != path.one_end
    ]
    return (*routes, *unused)


def _route_to(end: str, parent: dict[str, str | None]) -> tuple[str, ...]:
    route = [end]
    while (above := parent[route[-1]]) is not None:
        route.append(above)
    return tuple(reversed(route))


class VisitedPlacesRepository(ABC):
    @abstractmethod
    def get(self, being_id: BeingId) -> VisitedPlaces:
        """まだどこも訪れていない Being には空の記録を返す。返した集約を書き換えても、``save`` するまで保存先は変わらない。"""

    @abstractmethod
    def save(self, places: VisitedPlaces) -> None: ...


__all__ = ["VisitedPlace", "VisitedPlaces", "VisitedPlacesRepository", "WalkedPath"]
