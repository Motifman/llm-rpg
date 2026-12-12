from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.trigger import LookingAround
from ai_rpg_world.game_world.domain.condition.condition import Condition
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.value_object import DescriptionText, SpotId


@final
@dataclass(frozen=True)
class DistantView:
    when: Condition
    text: DescriptionText
    seen_in_dark: bool


@final
@dataclass(frozen=True)
class DistantViewsDeclaration:
    spot_id: SpotId
    views: tuple[DistantView, ...]

    def seen_now(self, facts: WorldFacts) -> tuple[DistantView, ...]:
        looking_around = LookingAround(facts.now())
        return tuple(view for view in self.views if view.when.holds(facts, looking_around))
