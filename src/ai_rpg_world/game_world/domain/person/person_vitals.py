from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING, Any, final

from ai_rpg_world.eventing import new_event_stamp
from ai_rpg_world.eventing.aggregate_root import AggregateRoot
from ai_rpg_world.game_world.domain.exception.person_exception import (
    HitPointsDoNotMatchLifeStateException,
    PersonAlreadyDeadException,
    PersonNotAliveException,
    PersonNotDownException,
    PersonStartsFallenException,
    StatusEffectKindRepeatedException,
)
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.person.life_state import (
    Alive,
    Dead,
    DiedAfterFalling,
    DiedOnTheSpot,
    Down,
    FallCause,
    LifeState,
    Starvation,
    StruckByPerson,
    SufferedStatusEffect,
)
from ai_rpg_world.game_world.domain.person.person_vitals_events import (
    FatigueLevelChangedEvent,
    HungerLevelChangedEvent,
    NoPreviousAction,
    PersonBecameBusyEvent,
    PersonBodyShownEvent,
    PersonDamagedEvent,
    PersonDiedEvent,
    PersonFellEvent,
    PersonHealedEvent,
    PersonRevivedEvent,
    PersonVitalsEvent,
    StatusEffectAddedEvent,
    StatusEffectEndedEvent,
)
from ai_rpg_world.game_world.domain.person.shown_body import BodyChange, LastShownBody, NothingShownYet, ShownBody
from ai_rpg_world.game_world.domain.person.status_effect import (
    NoPreviousStatusEffect,
    StatusEffect,
    StatusEffectMemento,
)
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.rules.fatigue_rule import FatigueRule
from ai_rpg_world.game_world.domain.rules.hunger_rule import HungerRule, NoHunger
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    FatigueAmount,
    HealAmount,
    HitPoints,
    HungerAmount,
    PersonId,
    Rate,
    StatusEffectType,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import (
    FreeToAct,
    InTheMiddleOfAction,
    ReadinessToAct,
    TravellingBetweenSpots,
    UnableToAct,
)
from ai_rpg_world.game_world.domain.whereabouts.occupant import DepartedPerson, PersonBody, PersonOccupant

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.action_attempt import Exertion
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
    from ai_rpg_world.game_world.domain.perception.perceiver import Perceiver
    from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
    from ai_rpg_world.game_world.domain.whereabouts.location import Location


@final
@dataclass(frozen=True)
class NotBusy:
    pass


@final
@dataclass(frozen=True)
class Busy:
    """``doing`` は、行為を始めたときに確定させた、していることの文。あとから行為の試みを引けないため。"""

    until: WorldTick
    doing: TextAboutPeople
    exertion: Exertion

    def lasts_beyond(self, now: WorldTick) -> bool:
        return now < self.until

    def kept_body_from_resting(self, now: WorldTick) -> bool:
        # now は過ぎたばかりの 1 tick の終わりなので、until ちょうどの tick も行為の途中だった
        return now <= self.until and not self.exertion.lets_body_rest()


@final
@dataclass(frozen=True)
class PersonVitalsMemento:
    person: PersonId
    hp: HitPoints
    life_state: LifeState
    hunger: HungerAmount
    fatigue: FatigueAmount
    status_effects: frozenset[StatusEffectMemento]
    busy: Busy | NotBusy
    last_shown: LastShownBody


class PersonVitals(AggregateRoot[PersonVitalsEvent]):
    def __init__(
        self,
        person: PersonId,
        hp: HitPoints,
        life_state: LifeState,
        hunger: HungerAmount,
        fatigue: FatigueAmount,
        status_effects: frozenset[StatusEffect],
        busy: Busy | NotBusy,
        last_shown: LastShownBody,
    ) -> None:
        super().__init__()
        has_hit_points = hp.current > 0
        if has_hit_points != isinstance(life_state, Alive):
            raise HitPointsDoNotMatchLifeStateException(
                f"{person.value} cannot have {hp.current} hit points while {life_state}"
            )
        effects = {effect.kind: effect for effect in status_effects}
        if len(effects) != len(status_effects):
            raise StatusEffectKindRepeatedException(f"{person.value} has one kind of status effect more than once")
        self._person = person
        self._hp = hp
        self._life_state = life_state
        self._hunger = hunger
        self._fatigue = fatigue
        self._status_effects = effects
        self._busy = busy
        self._last_shown = last_shown

    @classmethod
    def start(cls, person: PersonId, hp: HitPoints) -> PersonVitals:
        if hp.current == 0:
            raise PersonStartsFallenException(f"{person.value} cannot start with 0 hit points")
        return cls(person, hp, Alive(), HungerAmount(0), FatigueAmount(0), frozenset(), NotBusy(), NothingShownYet())

    @classmethod
    def from_memento(cls, memento: PersonVitalsMemento, nouns: DeclaredNouns) -> PersonVitals:
        nouns.require_declared_character(memento.person)
        if isinstance(memento.life_state, Down):
            memento.life_state.cause.require_declared_in(nouns)
        return cls(
            memento.person,
            memento.hp,
            memento.life_state,
            memento.hunger,
            memento.fatigue,
            frozenset(
                StatusEffect(nouns.status_effect_of(effect.kind), effect.expires_at)
                for effect in memento.status_effects
            ),
            memento.busy,
            memento.last_shown,
        )

    def memento(self) -> PersonVitalsMemento:
        return PersonVitalsMemento(
            person=self._person,
            hp=self._hp,
            life_state=self._life_state,
            hunger=self._hunger,
            fatigue=self._fatigue,
            status_effects=frozenset(
                StatusEffectMemento(effect.kind, effect.expires_at) for effect in self._status_effects.values()
            ),
            busy=self._busy,
            last_shown=self._last_shown,
        )

    @property
    def person(self) -> PersonId:
        return self._person

    def take_damage(self, amount: Damage, now: WorldTick, cause: FallCause, happened: WhereItHappened) -> None:
        self._require_alive("take damage")
        before = self._hp
        self._hp = before.damaged_by(amount)
        self._add(PersonDamagedEvent, amount=amount, hp_before=before, hp_after=self._hp, cause=cause)
        if self._hp.current == 0:
            self._life_state = Down(fell_at=now, cause=cause)
            self._add(PersonFellEvent, fell_at=now, cause=cause, happened=happened)

    def heal(self, amount: HealAmount) -> None:
        self._require_alive("be healed")
        before = self._hp
        self._hp = before.healed_by(amount)
        if self._hp != before:
            self._add(PersonHealedEvent, hp_before=before, hp_after=self._hp)

    def revive(self, hp_rate: Rate, now: WorldTick) -> None:
        if self.is_dead():
            raise PersonAlreadyDeadException(f"{self._person.value} cannot be revived after dying")
        if not isinstance(self._life_state, Down):
            raise PersonNotDownException(f"{self._person.value} is not down: {self._life_state}")
        # 起きたのに HP 0 のままにしないよう、率が小さくても 1 は戻す。
        # 100 * 0.29 が 28.99… になって 1 減らないよう、率は書かれた小数のまま掛ける。
        current = max(1, math.floor(self._hp.maximum * Fraction(str(hp_rate.value))))
        self._hp = HitPoints(current=current, maximum=self._hp.maximum)
        self._life_state = Alive()
        self._add(PersonRevivedEvent, revived_at=now, hp_after=self._hp)

    def pass_time(
        self,
        now: WorldTick,
        death: DeathRule,
        hunger: HungerRule | NoHunger,
        fatigue: FatigueRule,
        travelled: bool,
        happened: WhereItHappened,
    ) -> None:
        if isinstance(self._life_state, Alive):
            hunger.grow_in(self, now, happened)
        # 痛手を先にするので、期限の tick にも 1 回受け、書いた tick の数だけ痛む
        self._suffer_status_effects(now, happened)
        self._end_expired_status_effects(now)
        if self._rested_through(now, travelled):
            self.rest(fatigue.recovery_per_tick, fatigue)
        if isinstance(self._life_state, Down) and now >= self._life_state.fell_at + death.grace:
            self._life_state = Dead(died_at=now)
            self._add(PersonDiedEvent, died_at=now, how=DiedAfterFalling(), happened=happened)

    def die_on_the_spot(self, now: WorldTick, happened: WhereItHappened) -> None:
        self._require_alive("die on the spot")
        self._hp = HitPoints(current=0, maximum=self._hp.maximum)
        self._life_state = Dead(died_at=now)
        self._add(PersonDiedEvent, died_at=now, how=DiedOnTheSpot(), happened=happened)

    def die_where_fallen(self, now: WorldTick, happened: WhereItHappened) -> None:
        if not isinstance(self._life_state, Down):
            raise PersonNotDownException(f"{self._person.value} is not down: {self._life_state}")
        self._life_state = Dead(died_at=now)
        self._add(PersonDiedEvent, died_at=now, how=DiedOnTheSpot(), happened=happened)

    def add_status_effect(self, effect: StatusEffect) -> None:
        # 倒れた人にも付ける。断ると、相手を倒した痛手に続けて付ける行為が丸ごと巻き戻る (#2601)
        if self.is_dead():
            raise PersonNotAliveException(f"{self._person.value} cannot receive a status effect after dying")
        replaced = self._status_effects.get(effect.kind, NoPreviousStatusEffect())
        if isinstance(replaced, StatusEffect) and not effect.outlasts(replaced):
            return
        self._status_effects[effect.kind] = effect
        self._add(StatusEffectAddedEvent, effect=effect, replaced=replaced, felt=self.can_act())

    def cure_status_effect(self, kind: StatusEffectType) -> None:
        if self.is_dead():
            raise PersonNotAliveException(f"{self._person.value} cannot be cured after dying")
        cured = self._status_effects.get(kind)
        if cured is not None:
            self._end_status_effect(cured)

    def grow_hungry(self, now: WorldTick, rule: HungerRule, happened: WhereItHappened) -> None:
        self._require_alive("grow hungry")
        self._change_hunger(min(self._hunger + rule.per_tick, rule.limit), rule)
        if self._hunger >= rule.limit and isinstance(rule.starvation_damage, Damage):
            self.take_damage(rule.starvation_damage, now, Starvation(), happened)

    def satisfy_hunger(self, amount: HungerAmount, rule: HungerRule) -> None:
        self._require_alive("eat")
        self._change_hunger(HungerAmount(max(0, self._hunger.value - amount.value)), rule)

    def exert(self, rule: FatigueRule) -> None:
        self._require_alive("exert")
        self._change_fatigue(min(self._fatigue + rule.per_exertion, rule.limit), rule)

    def rest(self, amount: FatigueAmount, rule: FatigueRule) -> None:
        self._require_alive("rest")
        self._change_fatigue(FatigueAmount(max(0, self._fatigue.value - amount.value)), rule)

    def start_action(self, busy: Busy) -> None:
        self._require_alive("start an action")
        previous = NoPreviousAction() if isinstance(self._busy, NotBusy) else self._busy.until
        self._busy = busy
        self._add(PersonBecameBusyEvent, until=busy.until, previous_until=previous)

    def start_acting(self, busy: Busy, rule: FatigueRule) -> None:
        # 去った人と、この行為の効果で気を失った人は、疲れず、行っているあいだも持たない。断ると、起きた行為が無かったことになる
        if not self.can_act():
            return
        busy.exertion.tire(self, rule)
        # 行っている最中に始めた行為は、いまの行為の終わりを早めず、していることも変えない
        if isinstance(self._busy, Busy) and busy.until < self._busy.until:
            return
        self.start_action(busy)

    def note_shown(self) -> None:
        self._last_shown = ShownBody(hp=self._hp, hunger=self._hunger, fatigue=self._fatigue)
        self._add(PersonBodyShownEvent, shown=self._last_shown)

    def change_since_shown(self) -> BodyChange:
        return self._last_shown.change_to(self._hp, self._hunger, self._fatigue)

    def is_busy(self, now: WorldTick) -> bool:
        return isinstance(self._busy, Busy) and self._busy.lasts_beyond(now)

    def doing_at(self, now: WorldTick) -> Busy | NotBusy:
        return self._busy if self.is_busy(now) else NotBusy()

    def hp(self) -> HitPoints:
        return self._hp

    def hunger(self) -> HungerAmount:
        return self._hunger

    def fatigue(self) -> FatigueAmount:
        return self._fatigue

    def felt_status_effects(self) -> tuple[StatusEffect, ...]:
        return self._status_effects_in_order() if self.can_act() else ()

    def has_status_effect(self, kind: StatusEffectType) -> bool:
        return kind in self._status_effects

    def looks_to_others(self, fatigue: FatigueRule) -> tuple[DisplayName, ...]:
        tired = fatigue.level_of(self._fatigue).seen_as
        return (
            *(() if tired is None else (tired,)),
            *(look for effect in self._status_effects_in_order() for look in effect.declaration.looks()),
        )

    def can_act(self) -> bool:
        return isinstance(self._life_state, Alive)

    def acts_in_living_body(self, outcome_undecided: bool) -> bool:
        return self.can_act() and outcome_undecided

    def readiness_to_act(self, now: WorldTick, outcome_undecided: bool, travelling: bool) -> ReadinessToAct:
        # 死者が動ける世界でも、死者にはターンを回さない
        if not self.acts_in_living_body(outcome_undecided):
            return UnableToAct()
        if travelling:
            return TravellingBetweenSpots()
        if self.is_busy(now):
            return InTheMiddleOfAction()
        return FreeToAct()

    def life_state(self) -> LifeState:
        return self._life_state

    def is_dead(self) -> bool:
        return isinstance(self._life_state, Dead)

    def is_down(self) -> bool:
        return isinstance(self._life_state, Down)

    def occupant_in_world(self, departed_persons_act: bool) -> PersonOccupant:
        if departed_persons_act and self.is_dead():
            return DepartedPerson(self._person)
        return PersonBody(self._person)

    def perceiver_at(self, location: Location, departed_persons_act: bool, attentive: bool) -> Perceiver:
        # 知覚する人の型が person.life_state を読むので、モジュールの頭で import すると循環する。
        from ai_rpg_world.game_world.domain.perception.perceiver import (
            DeadPerceiver,
            DepartedPerceiver,
            LivingPerceiver,
        )

        if isinstance(self._life_state, Dead):
            if departed_persons_act:
                return DepartedPerceiver(person=self._person, location=location)
            return DeadPerceiver(person=self._person)
        return LivingPerceiver(person=self._person, life=self._life_state, location=location, attentive=attentive)

    def perceiver_after_leaving(self) -> Perceiver:
        from ai_rpg_world.game_world.domain.perception.perceiver import DeadPerceiver, PersonWhoLeftTheWorld

        if isinstance(self._life_state, Dead):
            return DeadPerceiver(person=self._person)
        return PersonWhoLeftTheWorld(person=self._person, life=self._life_state)

    def fatigue_reached_limit(self, rule: FatigueRule) -> bool:
        return self._fatigue >= rule.limit

    def _suffer_status_effects(self, now: WorldTick, happened: WhereItHappened) -> None:
        for effect in self._status_effects_in_order():
            if not self.can_act():
                return
            self.take_damage(effect.declaration.damage_per_tick, now, SufferedStatusEffect(effect.kind), happened)

    def _end_expired_status_effects(self, now: WorldTick) -> None:
        for effect in self._status_effects_in_order():
            if effect.has_expired(now):
                self._end_status_effect(effect)

    def _end_status_effect(self, effect: StatusEffect) -> None:
        del self._status_effects[effect.kind]
        self._add(StatusEffectEndedEvent, effect=effect, felt=self.can_act())

    def _status_effects_in_order(self) -> tuple[StatusEffect, ...]:
        # 保存から読むと集合の順になるので、run をまたいで同じ順になるよう名前で並べる
        return tuple(sorted(self._status_effects.values(), key=lambda effect: effect.kind.value))

    def _rested_through(self, now: WorldTick, travelled: bool) -> bool:
        if not self.can_act() or travelled:
            return False
        return not (isinstance(self._busy, Busy) and self._busy.kept_body_from_resting(now))

    def _change_hunger(self, after: HungerAmount, rule: HungerRule) -> None:
        level_before = rule.level_of(self._hunger)
        self._hunger = after
        level_after = rule.level_of(after)
        if level_after != level_before:
            self._add(HungerLevelChangedEvent, level_before=level_before, level_after=level_after)

    def _change_fatigue(self, after: FatigueAmount, rule: FatigueRule) -> None:
        level_before = rule.level_of(self._fatigue)
        self._fatigue = after
        level_after = rule.level_of(after)
        if level_after != level_before:
            self._add(FatigueLevelChangedEvent, level_before=level_before, level_after=level_after)

    def _require_alive(self, doing: str) -> None:
        if not isinstance(self._life_state, Alive):
            raise PersonNotAliveException(f"{self._person.value} cannot {doing} while {self._life_state}")

    def _add(self, event_type: type[PersonVitalsEvent], **fields: Any) -> None:
        self.add_event(
            event_type(
                **new_event_stamp(),
                person=self._person,
                **fields,
            )
        )
