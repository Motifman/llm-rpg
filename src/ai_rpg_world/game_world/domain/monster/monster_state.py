from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol, TypeVar, final

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.sound import HeardSound
from ai_rpg_world.game_world.domain.value_object import (
    DescriptionText,
    MonsterId,
    PersonId,
    SpotId,
    Ticks,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.route import NoRoute, Route
from ai_rpg_world.game_world.domain.whereabouts.whereabouts import PersonLeaving

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.monster import (
        MonsterAttack,
        MonsterDoingTexts,
        MonsterSenses,
        Temperament,
    )
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
    from ai_rpg_world.game_world.domain.monster.monster import Monster


_Choice = TypeVar("_Choice", SpotId, PersonId)


class MonsterWays(Protocol):
    def route(self, start: SpotId, destination: SpotId, within: frozenset[SpotId]) -> Route | NoRoute: ...

    def neighbours(self, spot: SpotId, within: frozenset[SpotId]) -> tuple[SpotId, ...]: ...


class WhatMonstersSense(Protocol):
    def heard_at(self, spot: SpotId, senses: MonsterSenses, listener: MonsterId) -> tuple[HeardSound, ...]: ...

    def standing_people_seen_at(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonId, ...]: ...

    def seen_leaving(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonLeaving, ...]: ...

    def ways(self) -> MonsterWays: ...

    def random(self) -> RandomSource: ...


@final
@dataclass(frozen=True)
class NotAttackedYet:
    pass


@final
@dataclass(frozen=True)
class NotFollowing:
    pass


@final
@dataclass(frozen=True)
class MoveAlong:
    route: Route

    def carry_out(self, monster: Monster, facts: WorldFacts, world: WorldAggregates) -> None:
        world.whereabouts().start_travel(monster.body(), self.route)


@final
@dataclass(frozen=True)
class AttackPerson:
    person: PersonId
    attack: MonsterAttack

    def carry_out(self, monster: Monster, facts: WorldFacts, world: WorldAggregates) -> None:
        # 襲いかかった文が、倒れた文より先に届くよう、襲ったことを先に起こす (#2547)
        monster.remember_attack_on(self.person, facts.now(), WhereItHappened.to(monster.body(), facts))
        self.attack.land_on(self.person, monster.monster_id, facts, world)


@final
@dataclass(frozen=True)
class StayPut:
    def carry_out(self, monster: Monster, facts: WorldFacts, world: WorldAggregates) -> None:
        pass


MonsterMove = MoveAlong | AttackPerson | StayPut


@final
@dataclass(frozen=True)
class MonsterSurroundings:
    monster: MonsterId
    here: SpotId
    home: SpotId
    territory: tuple[SpotId, ...]
    heard: tuple[HeardSound, ...]
    standing: tuple[PersonId, ...]
    leaving: tuple[PersonLeaving, ...]
    ways: MonsterWays
    random: RandomSource
    now: WorldTick
    gives_up_after: Ticks
    temperament: Temperament
    attack: MonsterAttack
    hurt_enough_to_flee: bool
    ready_to_attack: bool

    def sound_to_follow(self) -> HeardSound | None:
        # 自分の場所で鳴った音では動かない。人がいれば見えるので、聞いて向かう先にならない (D2421-2)
        reachable = [sound for sound in self.heard if sound.origin != self.here and self.can_reach(sound.origin)]
        if not reachable:
            return None
        return max(reachable, key=lambda sound: sound.level.value)

    def reaction_to_sight(self) -> MonsterState | None:
        if not self.standing:
            return None
        if self.hurt_enough_to_flee or self.temperament.flees_on_sight():
            return Fleeing(threat=self._one_of(self.standing), last_seen=self.now)
        if self.temperament.chases_on_sight(self.here in self.territory):
            return Chasing(prey=self._one_of(self.standing))
        return None

    def sees_standing(self, person: PersonId) -> bool:
        return person in self.standing

    def leaving_of(self, person: PersonId) -> PersonLeaving | None:
        return next((leaving for leaving in self.leaving if leaving.person == person), None)

    def can_reach(self, spot: SpotId) -> bool:
        return isinstance(self.ways.route(self.here, spot, self._within()), Route)

    def move_to(self, spot: SpotId) -> MonsterMove:
        if spot == self.here:
            return StayPut()
        route = self.ways.route(self.here, spot, self._within())
        if isinstance(route, NoRoute):
            return StayPut()
        return MoveAlong(route)

    def move_away(self) -> MonsterMove:
        if self.here != self.home:
            return self.move_to(self.home)
        neighbours = self.ways.neighbours(self.here, self._within())
        if not neighbours:
            return StayPut()
        return self.move_to(self._one_of(neighbours))

    def _within(self) -> frozenset[SpotId]:
        # どの気性のモンスターも縄張りの外へは道を選ばない。縄張りの外は、そのモンスターには無いのと同じ (D2453)
        return frozenset(self.territory)

    def _one_of(self, choices: tuple[_Choice, ...]) -> _Choice:
        # 1 つしか無いときはくじを引かない。モンスターのそばに人が 1 人しかいない run で乱数の並びを変えない
        if len(choices) == 1:
            return choices[0]
        return choices[int(self.random.next_fraction() * len(choices))]


@final
@dataclass(frozen=True)
class Resting:
    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        seen = around.reaction_to_sight()
        if seen is not None:
            return seen
        sound = around.sound_to_follow()
        if sound is None:
            return self
        return Investigating(spot=sound.origin, since=around.now)

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return StayPut()

    def chasing(self, person: PersonId) -> MonsterState:
        return Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.resting


@final
@dataclass(frozen=True)
class Investigating:
    spot: SpotId
    since: WorldTick

    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        seen = around.reaction_to_sight()
        if seen is not None:
            return seen
        sound = around.sound_to_follow()
        if sound is not None:
            return Investigating(spot=sound.origin, since=around.now)
        if self.since.has_passed(around.gives_up_after, around.now) or not (
            self.spot == around.here or around.can_reach(self.spot)
        ):
            return Returning().after_sensing(around)
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return around.move_to(self.spot)

    def chasing(self, person: PersonId) -> MonsterState:
        return Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.investigating


@final
@dataclass(frozen=True)
class Chasing:
    prey: PersonId
    following: SpotId | NotFollowing = NotFollowing()

    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        if around.sees_standing(self.prey):
            if not around.temperament.keeps_chasing_into(around.here in around.territory):
                return Returning().after_sensing(around)
            return replace(self, following=NotFollowing())
        leaving = around.leaving_of(self.prey)
        if leaving is not None:
            if not around.temperament.keeps_chasing_into(leaving.toward in around.territory):
                return Returning().after_sensing(around)
            return replace(self, following=leaving.toward)
        seen = around.reaction_to_sight()
        if seen is not None:
            return seen
        if not around.temperament.searches_for_lost_prey():
            return Returning().after_sensing(around)
        return Searching(spot=around.here, since=around.now)

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        if around.sees_standing(self.prey):
            if around.ready_to_attack:
                return AttackPerson(self.prey, around.attack)
            return StayPut()
        if isinstance(self.following, SpotId):
            return around.move_to(self.following)
        return StayPut()

    def chasing(self, person: PersonId) -> MonsterState:
        return self if person == self.prey else Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.chasing


@final
@dataclass(frozen=True)
class Searching:
    spot: SpotId
    since: WorldTick

    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        seen = around.reaction_to_sight()
        if seen is not None:
            return seen
        if self.since.has_passed(around.gives_up_after, around.now):
            return Returning().after_sensing(around)
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return around.move_to(self.spot)

    def chasing(self, person: PersonId) -> MonsterState:
        return Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.searching


@final
@dataclass(frozen=True)
class Returning:
    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        seen = around.reaction_to_sight()
        if seen is not None:
            return seen
        if around.here == around.home:
            return Resting()
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return around.move_to(around.home)

    def chasing(self, person: PersonId) -> MonsterState:
        return Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.returning


@final
@dataclass(frozen=True)
class Fleeing:
    threat: PersonId
    last_seen: WorldTick

    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        if around.sees_standing(self.threat):
            return replace(self, last_seen=around.now)
        # 見えなくなってすぐ帰ると、ねぐらに人が立ち続けたとき 2 tick ごとに逃げては戻る (D2421-3)
        if self.last_seen.has_passed(around.gives_up_after, around.now):
            return Returning().after_sensing(around)
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        if around.sees_standing(self.threat):
            return around.move_away()
        return StayPut()

    def chasing(self, person: PersonId) -> MonsterState:
        return Chasing(prey=person)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.fleeing


MonsterState = Resting | Investigating | Chasing | Searching | Returning | Fleeing
