from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
@dataclass(frozen=True)
class AnnounceEffect:
    audience: PeopleSelection
    text: TextWithWorldValues

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        world.scenario_progress().note_announcement_made(
            self.audience.select(facts, trigger), self.text.read_in(facts, trigger), facts.now()
        )

    def requirements(self) -> Requirements:
        return self.audience.requirements().combined_with(self.text.requirements())
