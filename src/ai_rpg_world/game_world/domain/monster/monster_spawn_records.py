from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.game_world_exception import require_distinct_memento_keys
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterKillAlreadyNotedException
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpawnId, PersonId, WorldId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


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
    kills: tuple[MonsterKill, ...]

    def __post_init__(self) -> None:
        require_distinct_memento_keys(
            [kill.monster for kill in self.kills], f"world {self.world_id.value} notes a monster killed twice"
        )


@final
class MonsterSpawnRecords:
    def __init__(self, world_id: WorldId, kills: tuple[MonsterKill, ...]) -> None:
        self._world_id = world_id
        self._kills = list(kills)

    @classmethod
    def start(cls, world_id: WorldId) -> MonsterSpawnRecords:
        return cls(world_id, ())

    @classmethod
    def from_memento(cls, memento: MonsterSpawnRecordsMemento, nouns: DeclaredNouns) -> MonsterSpawnRecords:
        for kill in memento.kills:
            nouns.monster_spawn_of(kill.spawn)
        return cls(memento.world_id, memento.kills)

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> MonsterSpawnRecordsMemento:
        return MonsterSpawnRecordsMemento(world_id=self._world_id, kills=tuple(self._kills))

    def note_kill(self, monster: MonsterId, spawn: MonsterSpawnId, killed_by: PersonId, at: WorldTick) -> None:
        if any(kill.monster == monster for kill in self._kills):
            raise MonsterKillAlreadyNotedException(f"{monster.value} is already noted as killed")
        self._kills.append(MonsterKill(monster=monster, spawn=spawn, killed_by=killed_by, at=at))

    def was_killed(self, spawn: MonsterSpawnId) -> bool:
        return any(kill.spawn == spawn for kill in self._kills)
