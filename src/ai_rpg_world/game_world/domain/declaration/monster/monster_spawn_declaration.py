from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import MonsterSpawnCountBelowOneException
from ai_rpg_world.game_world.domain.value_object import Count, MonsterSpawnId, MonsterSpecId, SpotId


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
