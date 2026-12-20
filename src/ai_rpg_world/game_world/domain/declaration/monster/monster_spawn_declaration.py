from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import MonsterSpawnCountBelowOneException
from ai_rpg_world.game_world.domain.value_object import Count, MonsterSpawnId, MonsterSpecId, SpotId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration


@final
@dataclass(frozen=True)
class MonsterSpawnDeclaration:
    spawn_id: MonsterSpawnId
    spec: MonsterSpecId
    count: Count
    home: SpotId
    territory: tuple[SpotId, ...]

    def __post_init__(self) -> None:
        if self.count.value < 1:
            raise MonsterSpawnCountBelowOneException(
                f"MonsterSpawnDeclaration {self.spawn_id.value} count must be >= 1, got {self.count.value}"
            )

    def territory_flaws(self, at: Callable[[str], DesignLocation]) -> list[DesignFlaw]:
        if not self.territory:
            return [DesignFlaw(at("territory"), "the territory has no spot")]
        if self.home not in self.territory:
            return [DesignFlaw(at("home"), f"home {self.home.value!r} is not in the territory")]
        return []

    def disconnected_territory_flaws(
        self, at: Callable[[str], DesignLocation], passages: Iterable[PassageDeclaration]
    ) -> list[DesignFlaw]:
        # モンスターは縄張りの外へ道を選ばない (D2453)。ねぐらと行き来できない場所は、モンスターが着けないか、着いたら帰れない
        inside = [passage for passage in passages if set(passage.ends) <= set(self.territory)]
        from_home = _reached_from(self.home, inside, forward=True)
        to_home = _reached_from(self.home, inside, forward=False)
        return [
            DesignFlaw(
                at(f"territory[{index}]"),
                f"{spot.value!r} cannot be reached from and back to home {self.home.value!r} inside the territory",
            )
            for index, spot in enumerate(self.territory)
            if spot not in from_home or spot not in to_home
        ]


def _reached_from(start: SpotId, passages: list[PassageDeclaration], forward: bool) -> set[SpotId]:
    reached = {start}
    frontier = [start]
    while frontier:
        here = frontier.pop()
        for passage in passages:
            there = passage.far_end_from(here) if forward else _near_end_toward(passage, here)
            if there is not None and there not in reached:
                reached.add(there)
                frontier.append(there)
    return reached


def _near_end_toward(passage: PassageDeclaration, here: SpotId) -> SpotId | None:
    return next((end for end in passage.ends if end != here and passage.far_end_from(end) == here), None)
