from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.lighting.lighting import Lighting
from ai_rpg_world.game_world.domain.lighting.lighting_conditions import LightingConditions
from ai_rpg_world.game_world.domain.value_object import SpotId

if TYPE_CHECKING:
    # 実行時に import すると循環する。
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot


@final
@dataclass(frozen=True)
class SpotAsLit:
    spot: SpotId
    lighting: Lighting


@final
@dataclass(frozen=True)
class LightingOfSpots:
    by_spot: Mapping[SpotId, Lighting]

    def __post_init__(self) -> None:
        object.__setattr__(self, "by_spot", MappingProxyType(dict(self.by_spot)))

    @classmethod
    def at_this_moment(cls, facts: WorldFacts) -> LightingOfSpots:
        return cls({spot.spot_id: LightingConditions.at(spot, facts).lighting() for spot in facts.nouns().all_spots()})

    def as_lit(self, here: SpotId | NotAtSpot) -> SpotAsLit | NotAtSpot:
        return SpotAsLit(here, self.by_spot[here]) if isinstance(here, SpotId) else here
