from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.leaf_condition import LeafCondition
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.declaration.monster import MonsterSpawnDeclaration
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


@final
@dataclass(frozen=True)
class MonsterKilledCondition(LeafCondition):
    spawn: MonsterSpawnDeclaration
    failure_text: TextWithUnassignedPeople | NoText

    def holds(self, facts: WorldFacts, trigger: Trigger) -> bool:
        return facts.monster_spawn_records().was_killed(self.spawn.spawn_id)

    def _requirements_besides_text(self) -> Requirements:
        return Requirements.nothing()
