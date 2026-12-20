from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.game_world_exception import require_distinct_memento_keys
from ai_rpg_world.game_world.domain.exception.monster_exception import (
    MonsterKillAlreadyNotedException,
    MonsterNeverSpawnedException,
    MonsterSpawnAlreadyInWorldException,
)
from ai_rpg_world.game_world.domain.lighting import Lighting, NoLightNoted
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
    from ai_rpg_world.game_world.domain.declaration.monster import MonsterSpawnDeclaration
    from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot


@final
@dataclass(frozen=True)
class SpawnedMonster:
    monster: MonsterId
    spawn: MonsterSpawnId
    in_world: bool


@final
@dataclass(frozen=True)
class MonsterInLight:
    monster: MonsterId
    spot: SpotId
    lighting: Lighting


@final
@dataclass(frozen=True)
class MonsterKill:
    monster: MonsterId
    spawn: MonsterSpawnId
    killed_by: PersonId
    at: WorldTick


@final
@dataclass(frozen=True)
class MonsterSpawnRecordsMemento:
    world_id: WorldId
    spawned: tuple[SpawnedMonster, ...]
    kills: tuple[MonsterKill, ...]
    in_light: tuple[MonsterInLight, ...]

    def __post_init__(self) -> None:
        require_distinct_memento_keys(
            [spawned.monster for spawned in self.spawned], f"world {self.world_id.value} spawns a monster twice"
        )
        require_distinct_memento_keys(
            [kill.monster for kill in self.kills], f"world {self.world_id.value} notes a monster killed twice"
        )
        require_distinct_memento_keys(
            [seen.monster for seen in self.in_light], f"world {self.world_id.value} notes the light of a monster twice"
        )
        came = {(spawned.monster, spawned.spawn) for spawned in self.spawned}
        for kill in self.kills:
            if (kill.monster, kill.spawn) not in came:
                raise MonsterNeverSpawnedException(
                    f"{kill.monster.value} is noted as killed, but never spawned from {kill.spawn.value}"
                )


@final
class MonsterSpawnRecords:
    def __init__(
        self,
        world_id: WorldId,
        spawned: tuple[SpawnedMonster, ...],
        kills: tuple[MonsterKill, ...],
        in_light: tuple[MonsterInLight, ...],
    ) -> None:
        self._world_id = world_id
        self._spawned = list(spawned)
        self._kills = list(kills)
        self._in_light = in_light

    @classmethod
    def start(cls, world_id: WorldId) -> MonsterSpawnRecords:
        return cls(world_id, (), (), ())

    @classmethod
    def from_memento(cls, memento: MonsterSpawnRecordsMemento, nouns: DeclaredNouns) -> MonsterSpawnRecords:
        for spawn in [spawned.spawn for spawned in memento.spawned] + [kill.spawn for kill in memento.kills]:
            nouns.monster_spawn_of(spawn)
        for seen in memento.in_light:
            nouns.spot_of(seen.spot)
        return cls(memento.world_id, memento.spawned, memento.kills, memento.in_light)

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> MonsterSpawnRecordsMemento:
        return MonsterSpawnRecordsMemento(
            world_id=self._world_id, spawned=tuple(self._spawned), kills=tuple(self._kills), in_light=self._in_light
        )

    def note_spawned(self, spawn: MonsterSpawnDeclaration) -> None:
        if self.is_in_world(spawn.spawn_id):
            raise MonsterSpawnAlreadyInWorldException(f"{spawn.spawn_id.value} is already in the world")
        # 湧き直した個体は別の個体なので、前の個体の ID を使い回さず続きの番号にする (D2602)
        spawned_before = sum(spawned.spawn == spawn.spawn_id for spawned in self._spawned)
        self._spawned += [
            SpawnedMonster(MonsterId(f"{spawn.spawn_id.value}_{spawned_before + index}"), spawn.spawn_id, in_world=True)
            for index in range(1, spawn.count.value + 1)
        ]

    def note_left(self, spawn: MonsterSpawnId) -> None:
        self._spawned = [
            replace(spawned, in_world=False) if spawned.spawn == spawn else spawned for spawned in self._spawned
        ]

    def note_light(self, in_light: tuple[MonsterInLight, ...]) -> None:
        self._in_light = in_light

    def light_noted(self, monster: MonsterId, here: SpotId | NotAtSpot) -> Lighting | NoLightNoted:
        # 控えたあとに着いた場所の明るさは控えに無い。前にいた場所の明るさで代えない
        for noted in self._in_light:
            if noted.monster == monster and noted.spot == here:
                return noted.lighting
        return NoLightNoted()

    def is_in_world(self, spawn: MonsterSpawnId) -> bool:
        return any(spawned.in_world for spawned in self._spawned if spawned.spawn == spawn)

    def in_world(self) -> tuple[MonsterId, ...]:
        return tuple(spawned.monster for spawned in self._spawned if spawned.in_world)

    def in_world_from(self, spawn: MonsterSpawnId) -> tuple[MonsterId, ...]:
        return tuple(spawned.monster for spawned in self._spawned if spawned.in_world and spawned.spawn == spawn)

    def spec_of(self, monster: MonsterId, nouns: DeclaredNouns) -> MonsterSpecId:
        for spawned in self._spawned:
            if spawned.monster == monster:
                return nouns.monster_spawn_of(spawned.spawn).spec
        raise MonsterNeverSpawnedException(f"{monster.value} has never spawned in {self._world_id.value}")

    def called(self, monster: MonsterId, nouns: DeclaredNouns) -> DisplayName:
        return nouns.monster_called(self.spec_of(monster, nouns), self.number_of(monster, nouns))

    def number_of(self, monster: MonsterId, nouns: DeclaredNouns) -> MonsterNumber:
        spec = self.spec_of(monster, nouns)
        same_kind = [spawned.monster for spawned in self._spawned if nouns.monster_spawn_of(spawned.spawn).spec == spec]
        return MonsterNumber(same_kind.index(monster) + 1)

    def note_kill(self, monster: MonsterId, spawn: MonsterSpawnId, killed_by: PersonId, at: WorldTick) -> None:
        if not any(spawned.monster == monster and spawned.spawn == spawn for spawned in self._spawned):
            raise MonsterNeverSpawnedException(f"{monster.value} never spawned from {spawn.value}")
        if any(kill.monster == monster for kill in self._kills):
            raise MonsterKillAlreadyNotedException(f"{monster.value} is already noted as killed")
        self._kills.append(MonsterKill(monster=monster, spawn=spawn, killed_by=killed_by, at=at))

    def was_killed(self, spawn: MonsterSpawnId) -> bool:
        return any(kill.spawn == spawn for kill in self._kills)
