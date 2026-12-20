from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Subject
from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import (
    StatusEffectDeclaration,
    require_status_effect_ticks,
)
from ai_rpg_world.game_world.domain.effect.fell_midway import died_midway
from ai_rpg_world.game_world.domain.person.status_effect import StatusEffect
from ai_rpg_world.game_world.domain.value_object import Ticks

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
@dataclass(frozen=True)
class AddStatusEffectEffect:
    who: Subject
    status_effect: StatusEffectDeclaration
    ticks: Ticks

    def __post_init__(self) -> None:
        require_status_effect_ticks(self.ticks)

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if died_midway(person, world):
            return
        world.vitals(person).add_status_effect(StatusEffect(self.status_effect, expires_at=facts.now() + self.ticks))

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class CureStatusEffectEffect:
    who: Subject
    status_effect: StatusEffectDeclaration

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if died_midway(person, world):
            return
        world.vitals(person).cure_status_effect(self.status_effect.status_effect_type)

    def requirements(self) -> Requirements:
        return self.who.requirements()
