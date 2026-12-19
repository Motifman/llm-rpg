from __future__ import annotations

from typing import final

from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.game_world.application.monster.drop_monster_loot import DropMonsterLoot, DropMonsterLootCommand
from ai_rpg_world.game_world.domain.monster import MonsterDiedEvent


@final
class DropMonsterLootHandler(EventHandler[MonsterDiedEvent]):
    def __init__(self, drop_monster_loot: DropMonsterLoot) -> None:
        self._drop_monster_loot = drop_monster_loot

    def handle(self, event: MonsterDiedEvent) -> None:
        self._drop_monster_loot(DropMonsterLootCommand(monster=event.monster, spec=event.spec))
