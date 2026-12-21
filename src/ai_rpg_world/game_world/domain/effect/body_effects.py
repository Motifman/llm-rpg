from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Subject
from ai_rpg_world.game_world.domain.effect.fell_midway import fell_midway
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths
from ai_rpg_world.game_world.domain.value_object import Damage, FatigueAmount, HealAmount, HungerAmount, Rate
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
@dataclass(frozen=True)
class DamageEffect:
    who: Subject
    amount: Damage

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        victim = self.who.person_in(trigger)
        if fell_midway(victim, world):
            return
        vitals = world.vitals(victim)
        happened = WhereItHappened.to(PersonBody(victim), facts)
        vitals.take_damage(self.amount, facts.now(), trigger.fall_cause_for(victim), happened)
        world.whereabouts().stop_travel_if_fallen(victim, vitals.life_state())

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class KillEffect:
    who: Subject

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        victim = self.who.person_in(trigger)
        vitals = world.vitals(victim)
        happened = WhereItHappened.to(PersonBody(victim), facts)
        if not fell_midway(victim, world):
            vitals.die_on_the_spot(facts.now(), happened)
        elif vitals.is_down():
            vitals.die_where_fallen(facts.now(), happened)
        world.whereabouts().stop_travel_if_fallen(victim, vitals.life_state())
        WorldCatchesUpWithDeaths.catch_up({victim: vitals.life_state()}, facts, world)

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class HealEffect:
    who: Subject
    amount: HealAmount

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if fell_midway(person, world):
            return
        world.vitals(person).heal(self.amount)

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class ReviveEffect:
    who: Subject
    hp_rate: Rate

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        world.vitals(self.who.person_in(trigger)).revive(self.hp_rate, facts.now())

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class SatisfyHungerEffect:
    who: Subject
    amount: HungerAmount

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if fell_midway(person, world):
            return
        facts.rules().hunger.satisfy_in(world.vitals(person), self.amount)

    def requirements(self) -> Requirements:
        return replace(self.who.requirements(), uses_hunger=True)


@final
@dataclass(frozen=True)
class RestEffect:
    who: Subject
    amount: FatigueAmount

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if fell_midway(person, world):
            return
        world.vitals(person).rest(self.amount, facts.rules().fatigue)

    def requirements(self) -> Requirements:
        return self.who.requirements()
