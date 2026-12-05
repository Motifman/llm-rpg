from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpawnId, PersonId, WorldTick


@final
@dataclass(frozen=True)
class NoteMonsterKillCommand:
    monster: MonsterId
    spawn: MonsterSpawnId
    killed_by: PersonId
    at: WorldTick


@final
class NoteMonsterKill:
    def __init__(self, scope: CommandScope) -> None:
        self._scope = scope

    def __call__(self, command: NoteMonsterKillCommand) -> None:
        def work(session: WorldSession) -> None:
            session.aggregates().monster_spawn_records().note_kill(
                command.monster, command.spawn, command.killed_by, command.at
            )

        self._scope.run(work)
