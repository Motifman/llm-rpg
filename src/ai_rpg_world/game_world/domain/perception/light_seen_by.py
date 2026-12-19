from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.perception.perception_senses import PerceptionSenses
from ai_rpg_world.game_world.domain.value_object import SpotId


@final
@dataclass(frozen=True)
class LightWhenTold:
    def lighting_at(self, spot: SpotId, senses: PerceptionSenses) -> Lighting:
        return senses.lighting_at(spot)


@final
@dataclass(frozen=True)
class LightBeforeItHappened:
    lighting: Lighting

    def lighting_at(self, spot: SpotId, senses: PerceptionSenses) -> Lighting:
        return self.lighting


LightSeenBy = LightWhenTold | LightBeforeItHappened
