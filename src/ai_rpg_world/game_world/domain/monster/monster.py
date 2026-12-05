from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.domain.declaration.monster import (
    MonsterDoingTexts,
    MonsterSpawnDeclaration,
    MonsterSpecDeclaration,
)
from ai_rpg_world.game_world.domain.exception.game_world_exception import MementoDoesNotMatchDesignException
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterAlreadyDeadException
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
from ai_rpg_world.game_world.domain.whereabouts.occupant import MonsterBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class Resting:
    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.resting


MonsterState = Resting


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


MonsterEvent = MonsterSpawnedEvent | MonsterDamagedEvent | MonsterDiedEvent


@final
@dataclass(frozen=True)
class MonsterMemento:
    monster_id: MonsterId
    spec: MonsterSpecId
    spawn: MonsterSpawnId
    number: MonsterNumber
    hp: HitPoints
    state: MonsterState


class Monster(AggregateRoot[MonsterEvent]):
    def __init__(
        self,
        monster_id: MonsterId,
        spec: MonsterSpecDeclaration,
        spawn: MonsterSpawnDeclaration,
        number: MonsterNumber,
        hp: HitPoints,
        state: MonsterState,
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
        for spawn in nouns.all_monster_spawns():
            for index in range(1, spawn.count.value + 1):
                numbers[spawn.spec] = numbers.get(spawn.spec, 0) + 1
                monsters.append(
                    cls.spawn(
                        MonsterId(f"{spawn.spawn_id.value}_{index}"),
                        spawn,
                        nouns.monster_spec_of(spawn.spec),
                        MonsterNumber(numbers[spawn.spec]),
                        now,
                    )
                )
        return tuple(monsters)

    @classmethod
    def from_memento(cls, memento: MonsterMemento, nouns: DeclaredNouns) -> Monster:
        return cls(
            memento.monster_id,
            nouns.monster_spec_of(memento.spec),
            nouns.monster_spawn_of(memento.spawn),
            memento.number,
            memento.hp,
            memento.state,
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
        if self.is_dead():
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

    def body(self) -> MonsterBody:
        return MonsterBody(self._monster_id)

    def home(self) -> SpotId:
        return self._spawn.home

    def number(self) -> MonsterNumber:
        return self._number

    def called(self, nouns: DeclaredNouns) -> DisplayName:
        # 同じ種類の獣が世界に 1 匹だけなら番号は要らない。2 匹以上なら、居合わせた獣を名前で選び分けられるように番号を付ける
        same_kind = sum(spawn.count.value for spawn in nouns.all_monster_spawns() if spawn.spec == self._spawn.spec)
        if same_kind == 1:
            return self._spec.name
        return DisplayName(f"{self._spec.name.text} ({self._number.value})")

    def health(self) -> HitPoints:
        return self._hp

    def is_dead(self) -> bool:
        return self._hp.current == 0

    def state(self) -> MonsterState:
        return self._state
