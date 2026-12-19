from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Subject
from ai_rpg_world.game_world.domain.person.person_vitals_events import PersonDiedEvent, PersonFellEvent
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths
from ai_rpg_world.game_world.domain.value_object import Damage, FatigueAmount, HealAmount, HungerAmount, PersonId, Rate

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


def _fell_midway(person: PersonId, world: WorldAggregates) -> bool:
    # 生死の値を効果の始めと比べると、起こされて同じ tick に倒れ直した人を、前から倒れていた人と取り違える。
    # 出たイベントで見れば、小さな範囲の巻き戻しで倒れたことが無くなったときも合う (#2604)
    fell = any(
        isinstance(event, (PersonFellEvent, PersonDiedEvent)) and event.person == person
        for event in world.events_in_this_effect()
    )
    return fell and not world.vitals(person).can_act()


@final
@dataclass(frozen=True)
class DamageEffect:
    who: Subject
    amount: Damage

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        victim = self.who.person_in(trigger)
        if _fell_midway(victim, world):
            return
        world.vitals(victim).take_damage(self.amount, facts.now(), trigger.fall_cause_for(victim))

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class KillEffect:
    who: Subject

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        victim = self.who.person_in(trigger)
        vitals = world.vitals(victim)
        if not _fell_midway(victim, world):
            vitals.die_on_the_spot(facts.now())
        elif vitals.is_down():
            vitals.die_where_fallen(facts.now())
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
        if _fell_midway(person, world):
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
        if _fell_midway(person, world):
            return
        world.vitals(person).satisfy_hunger(self.amount, facts.rules().hunger)

    def requirements(self) -> Requirements:
        return self.who.requirements()


@final
@dataclass(frozen=True)
class RestEffect:
    who: Subject
    amount: FatigueAmount

    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        person = self.who.person_in(trigger)
        if _fell_midway(person, world):
            return
        world.vitals(person).rest(self.amount, facts.rules().fatigue)

    def requirements(self) -> Requirements:
        return self.who.requirements()
