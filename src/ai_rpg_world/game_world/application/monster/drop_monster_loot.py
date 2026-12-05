from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpecId
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody


@final
@dataclass(frozen=True)
class DropMonsterLootCommand:
    monster: MonsterId
    spec: MonsterSpecId


@final
class DropMonsterLoot:
    def __init__(self, scope: CommandScope, design: WorldDesign) -> None:
        self._scope = scope
        self._design = design

    def __call__(self, command: DropMonsterLootCommand) -> None:
        def work(session: WorldSession) -> None:
            facts = session.facts()
            where = facts.whereabouts().spot_standing_on(MonsterBody(command.monster))
            self._design.nouns.monster_spec_of(command.spec).leave_loot_at(where, facts, session.aggregates())

        self._scope.run(work)
