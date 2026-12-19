from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.domain.declaration.monster import MonsterSpawnDeclaration, MonsterSpecDeclaration
from ai_rpg_world.game_world.domain.exception.game_world_exception import MementoDoesNotMatchDesignException
from ai_rpg_world.game_world.domain.exception.monster_exception import (
    MonsterAlreadyDeadException,
    MonsterNotChasingException,
)
from ai_rpg_world.game_world.domain.monster.monster_state import (
    Chasing,
    Fleeing,
    MonsterMove,
    MonsterState,
    MonsterSurroundings,
    NotAttackedYet,
    Resting,
    StayPut,
    WhatMonstersSense,
)
from ai_rpg_world.game_world.domain.sound import HeardSound
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DescriptionText,
    DisplayName,
    HitPoints,
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.whereabouts.occupant import MonsterBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True, kw_only=True)
class MonsterSpawnedEvent(DomainEvent):
    monster: MonsterId
    spec: MonsterSpecId
    spawn: MonsterSpawnId
    at: WorldTick


@final
@dataclass(frozen=True, kw_only=True)
class MonsterDamagedEvent(DomainEvent):
    monster: MonsterId
    amount: Damage
    hp_before: HitPoints
    hp_after: HitPoints
    by: PersonId
    at: WorldTick


@final
@dataclass(frozen=True, kw_only=True)
class MonsterDiedEvent(DomainEvent):
    monster: MonsterId
    spec: MonsterSpecId
    spawn: MonsterSpawnId
    killed_by: PersonId
    at: WorldTick


@final
@dataclass(frozen=True, kw_only=True)
class MonsterStateChangedEvent(DomainEvent):
    monster: MonsterId
    before: MonsterState
    after: MonsterState
    at: WorldTick

    def began_fleeing(self) -> bool:
        return isinstance(self.after, Fleeing) and not isinstance(self.before, Fleeing)


@final
@dataclass(frozen=True, kw_only=True)
class MonsterAttackedPersonEvent(DomainEvent):
    monster: MonsterId
    spec: MonsterSpecId
    person: PersonId
    at: WorldTick


MonsterEvent = (
    MonsterSpawnedEvent | MonsterDamagedEvent | MonsterDiedEvent | MonsterStateChangedEvent | MonsterAttackedPersonEvent
)


@final
@dataclass(frozen=True)
class MonsterMemento:
    monster_id: MonsterId
    spec: MonsterSpecId
    spawn: MonsterSpawnId
    number: MonsterNumber
    hp: HitPoints
    state: MonsterState
    last_attack: WorldTick | NotAttackedYet = field(default_factory=NotAttackedYet)


class Monster(AggregateRoot[MonsterEvent]):
    def __init__(
        self,
        monster_id: MonsterId,
        spec: MonsterSpecDeclaration,
        spawn: MonsterSpawnDeclaration,
        number: MonsterNumber,
        hp: HitPoints,
        state: MonsterState,
        last_attack: WorldTick | NotAttackedYet = NotAttackedYet(),
    ) -> None:
        super().__init__()
        if spawn.spec != spec.monster_spec_id:
            raise MementoDoesNotMatchDesignException(
                f"{monster_id.value} is a {spec.monster_spec_id.value}, but {spawn.spawn_id.value} spawns {spawn.spec.value}"
            )
        if hp.maximum != spec.max_hp.maximum:
            raise MementoDoesNotMatchDesignException(
                f"{monster_id.value} has max hp {hp.maximum}, but {spec.monster_spec_id.value} has {spec.max_hp.maximum}"
            )
        self._monster_id = monster_id
        self._spec = spec
        self._spawn = spawn
        self._number = number
        self._hp = hp
        self._state = state
        # 襲った時刻は状態でなく個体が持つ。追う相手を替えても、`every` より早く襲わないように
        self._last_attack = last_attack

    @classmethod
    def spawn(
        cls,
        monster_id: MonsterId,
        spawn: MonsterSpawnDeclaration,
        spec: MonsterSpecDeclaration,
        number: MonsterNumber,
        now: WorldTick,
    ) -> Monster:
        monster = cls(monster_id, spec, spawn, number, spec.max_hp, Resting())
        monster.add_event(
            MonsterSpawnedEvent(
                **new_event_stamp(), monster=monster_id, spec=spec.monster_spec_id, spawn=spawn.spawn_id, at=now
            )
        )
        return monster

    @classmethod
    def all_at_world_start(cls, nouns: DeclaredNouns, now: WorldTick) -> tuple[Monster, ...]:
        numbers: dict[MonsterSpecId, int] = {}
        monsters: list[Monster] = []
        for spawn, monster_id in _ids_by_spawn(nouns):
            numbers[spawn.spec] = numbers.get(spawn.spec, 0) + 1
            monsters.append(
                cls.spawn(monster_id, spawn, nouns.monster_spec_of(spawn.spec), MonsterNumber(numbers[spawn.spec]), now)
            )
        return tuple(monsters)

    @staticmethod
    def ids_in_spawn_order(nouns: DeclaredNouns) -> tuple[MonsterId, ...]:
        return tuple(monster_id for _, monster_id in _ids_by_spawn(nouns))

    @classmethod
    def from_memento(cls, memento: MonsterMemento, nouns: DeclaredNouns) -> Monster:
        return cls(
            memento.monster_id,
            nouns.monster_spec_of(memento.spec),
            nouns.monster_spawn_of(memento.spawn),
            memento.number,
            memento.hp,
            memento.state,
            memento.last_attack,
        )

    @property
    def monster_id(self) -> MonsterId:
        return self._monster_id

    def memento(self) -> MonsterMemento:
        return MonsterMemento(
            monster_id=self._monster_id,
            spec=self._spec.monster_spec_id,
            spawn=self._spawn.spawn_id,
            number=self._number,
            hp=self._hp,
            state=self._state,
            last_attack=self._last_attack,
        )

    def take_damage(self, amount: Damage, by: PersonId, now: WorldTick) -> None:
        if self.is_dead():
            raise MonsterAlreadyDeadException(f"{self._monster_id.value} is already dead")
        before = self._hp
        self._hp = before.damaged_by(amount)
        self.add_event(
            MonsterDamagedEvent(
                **new_event_stamp(),
                monster=self._monster_id,
                amount=amount,
                hp_before=before,
                hp_after=self._hp,
                by=by,
                at=now,
            )
        )
        if not self.is_dead():
            self._change_state(self._after_struck(by, now), now)
            return
        self.add_event(
            MonsterDiedEvent(
                **new_event_stamp(),
                monster=self._monster_id,
                spec=self._spec.monster_spec_id,
                spawn=self._spawn.spawn_id,
                killed_by=by,
                at=now,
            )
        )

    def sense(self, here: SpotId | NotAtSpot, world: WhatMonstersSense, now: WorldTick) -> None:
        # 移動の途中は着くまで決め直さない (人の「行っているあいだ」と同じ)
        if self.is_dead() or isinstance(here, NotAtSpot):
            return
        heard = world.heard_at(here, self._spec.senses, self._monster_id)
        self._change_state(self._state.after_sensing(self._surroundings(here, heard, world, now)), now)

    def next_move(self, here: SpotId | NotAtSpot, world: WhatMonstersSense, now: WorldTick) -> MonsterMove:
        if self.is_dead() or isinstance(here, NotAtSpot):
            return StayPut()
        return self._state.next_move(self._surroundings(here, (), world, now))

    def remember_attack_on(self, person: PersonId, now: WorldTick) -> None:
        if not isinstance(self._state, Chasing):
            raise MonsterNotChasingException(f"{self._monster_id.value} attacked {person.value} without chasing")
        self._last_attack = now
        self.add_event(
            MonsterAttackedPersonEvent(
                **new_event_stamp(), monster=self._monster_id, spec=self._spec.monster_spec_id, person=person, at=now
            )
        )

    def _after_struck(self, by: PersonId, now: WorldTick) -> MonsterState:
        if self._spec.flees_at(self._hp) or self._spec.temperament.flees_when_struck():
            return Fleeing(threat=by, last_seen=now)
        return self._state.chasing(by)

    def _change_state(self, after: MonsterState, now: WorldTick) -> None:
        if after == self._state:
            return
        before, self._state = self._state, after
        self.add_event(
            MonsterStateChangedEvent(**new_event_stamp(), monster=self._monster_id, before=before, after=after, at=now)
        )

    def _surroundings(
        self, here: SpotId, heard: tuple[HeardSound, ...], world: WhatMonstersSense, now: WorldTick
    ) -> MonsterSurroundings:
        senses = self._spec.senses
        return MonsterSurroundings(
            monster=self._monster_id,
            here=here,
            home=self._spawn.home,
            territory=self._spawn.territory,
            heard=heard,
            standing=world.standing_people_seen_at(here, senses),
            leaving=world.seen_leaving(here, senses),
            ways=world.ways(),
            random=world.random(),
            now=now,
            gives_up_after=self._spec.gives_up_after,
            temperament=self._spec.temperament,
            attack=self._spec.attack,
            hurt_enough_to_flee=self._spec.flees_at(self._hp),
            ready_to_attack=isinstance(self._last_attack, NotAttackedYet)
            or self._last_attack.has_passed(self._spec.attack.every, now),
        )

    def body(self) -> MonsterBody:
        return MonsterBody(self._monster_id)

    def spec_id(self) -> MonsterSpecId:
        return self._spec.monster_spec_id

    def home(self) -> SpotId:
        return self._spawn.home

    def number(self) -> MonsterNumber:
        return self._number

    def called(self, nouns: DeclaredNouns) -> DisplayName:
        # 居合わせた数でなく世界の数で決める。場所によって同じ獣の呼び名が変わらないように (D2420)
        same_kind = sum(spawn.count.value for spawn in nouns.all_monster_spawns() if spawn.spec == self._spawn.spec)
        if same_kind == 1:
            return self._spec.name
        return DisplayName(f"{self._spec.name.text} ({self._number.value})")

    def description(self) -> DescriptionText:
        return self._spec.description

    def health(self) -> HitPoints:
        return self._hp

    def is_dead(self) -> bool:
        return self._hp.current == 0

    def state(self) -> MonsterState:
        return self._state


def _ids_by_spawn(nouns: DeclaredNouns) -> tuple[tuple[MonsterSpawnDeclaration, MonsterId], ...]:
    return tuple(
        (spawn, MonsterId(f"{spawn.spawn_id.value}_{index}"))
        for spawn in nouns.all_monster_spawns()
        for index in range(1, spawn.count.value + 1)
    )
