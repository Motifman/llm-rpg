from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import require_status_effect_ticks
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterAttackIntervalBelowOneException,
    MonsterDropCountBelowOneException,
)
from ai_rpg_world.game_world.domain.lighting.lighting import Lighting
from ai_rpg_world.game_world.domain.lighting.sight_quality import SeesNothing
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person.life_state import StruckByMonster
from ai_rpg_world.game_world.domain.person.status_effect import StatusEffect
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    DescriptionText,
    DisplayName,
    HitPoints,
    ItemSpecId,
    MonsterId,
    MonsterSpecId,
    PersonId,
    Probability,
    Rate,
    SpotId,
    StatusEffectType,
    Ticks,
)
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
@dataclass(frozen=True)
class NoStatusEffectFromAttack:
    def may_take_hold_of(self, person: PersonId, facts: WorldFacts, world: WorldAggregates) -> None:
        pass


@final
@dataclass(frozen=True)
class StatusEffectFromAttack:
    status_effect: StatusEffectType
    ticks: Ticks
    chance: Probability

    def may_take_hold_of(self, person: PersonId, facts: WorldFacts, world: WorldAggregates) -> None:
        if facts.random().next_fraction() >= self.chance.value:
            return
        declaration = facts.nouns().status_effect_of(self.status_effect)
        world.vitals(person).add_status_effect(StatusEffect(declaration, expires_at=facts.now() + self.ticks))

    def __post_init__(self) -> None:
        require_status_effect_ticks(self.ticks)


@final
@dataclass(frozen=True)
class MonsterAttack:
    damage: Damage
    every: Ticks
    status_effect: StatusEffectFromAttack | NoStatusEffectFromAttack = NoStatusEffectFromAttack()

    def land_on(self, person: PersonId, monster: MonsterId, facts: WorldFacts, world: WorldAggregates) -> None:
        # 痛手を先にするので、この一撃で倒れた人には、状態の始まりの文が届かない
        happened = WhereItHappened.to(PersonBody(person), facts)
        world.vitals(person).take_damage(self.damage, facts.now(), StruckByMonster(monster), happened)
        self.status_effect.may_take_hold_of(person, facts, world)

    def __post_init__(self) -> None:
        if self.every.value < 1:
            raise MonsterAttackIntervalBelowOneException(f"MonsterAttack.every must be >= 1, got {self.every.value}")


@final
@dataclass(frozen=True)
class MonsterSenses:
    sees_in_dark: bool
    hears_from: Loudness

    def sees_people_in(self, lighting: Lighting) -> bool:
        seen_as = lighting.one_step_brighter() if self.sees_in_dark else lighting
        return seen_as.sight() != SeesNothing()


@final
@dataclass(frozen=True)
class Hostile:
    def chases_on_sight(self, in_territory: bool) -> bool:
        return True

    def flees_on_sight(self) -> bool:
        return False

    def keeps_chasing_into(self, in_territory: bool) -> bool:
        return True

    def searches_for_lost_prey(self) -> bool:
        return True

    def flees_when_struck(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class Territorial:
    def chases_on_sight(self, in_territory: bool) -> bool:
        return in_territory

    def flees_on_sight(self) -> bool:
        return False

    def keeps_chasing_into(self, in_territory: bool) -> bool:
        return in_territory

    def searches_for_lost_prey(self) -> bool:
        return False

    def flees_when_struck(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class Retaliating:
    def chases_on_sight(self, in_territory: bool) -> bool:
        return False

    def flees_on_sight(self) -> bool:
        return False

    def keeps_chasing_into(self, in_territory: bool) -> bool:
        return True

    def searches_for_lost_prey(self) -> bool:
        return True

    def flees_when_struck(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class Timid:
    def chases_on_sight(self, in_territory: bool) -> bool:
        return False

    def flees_on_sight(self) -> bool:
        return True

    def keeps_chasing_into(self, in_territory: bool) -> bool:
        return True

    def searches_for_lost_prey(self) -> bool:
        return True

    def flees_when_struck(self) -> bool:
        return True


Temperament = Hostile | Territorial | Retaliating | Timid


@final
@dataclass(frozen=True)
class NeverFlees:
    pass


@final
@dataclass(frozen=True)
class MonsterDrop:
    item_spec: ItemSpecId
    count: Count
    chance: Probability

    def fall_at(self, spot: SpotId, facts: WorldFacts, world: WorldAggregates) -> None:
        if facts.random().next_fraction() >= self.chance.value:
            return
        spec = facts.nouns().item_spec_of(self.item_spec)
        for _ in range(self.count.value):
            world.ground_items(spot).place(world.bring_item_into_world(spec, facts.now()))

    def __post_init__(self) -> None:
        if self.count.value < 1:
            raise MonsterDropCountBelowOneException(f"MonsterDrop.count must be >= 1, got {self.count.value}")


@final
@dataclass(frozen=True)
class MonsterSpecDeclaration:
    monster_spec_id: MonsterSpecId
    name: DisplayName
    description: DescriptionText
    max_hp: HitPoints
    attack: MonsterAttack
    senses: MonsterSenses
    temperament: Temperament
    flees_below: Rate | NeverFlees
    gives_up_after: Ticks
    drops: tuple[MonsterDrop, ...]

    def flees_at(self, hp: HitPoints) -> bool:
        return not isinstance(self.flees_below, NeverFlees) and hp.is_below(self.flees_below)

    def leave_loot_at(self, spot: SpotId, facts: WorldFacts, world: WorldAggregates) -> None:
        for drop in self.drops:
            drop.fall_at(spot, facts, world)
