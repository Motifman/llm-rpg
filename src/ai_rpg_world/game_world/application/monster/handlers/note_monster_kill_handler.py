from __future__ import annotations

from typing import final

from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.game_world.application.monster.note_monster_kill import NoteMonsterKill, NoteMonsterKillCommand
from ai_rpg_world.game_world.domain.monster import MonsterDiedEvent


@final
class NoteMonsterKillHandler(EventHandler[MonsterDiedEvent]):
    def __init__(self, note_monster_kill: NoteMonsterKill) -> None:
        self._note_monster_kill = note_monster_kill

    def handle(self, event: MonsterDiedEvent) -> None:
        self._note_monster_kill(
            NoteMonsterKillCommand(monster=event.monster, spawn=event.spawn, killed_by=event.killed_by, at=event.at)
        )
