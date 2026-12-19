from __future__ import annotations

from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.lighting import LightingOfSpots
from ai_rpg_world.game_world.domain.monster.monster import Monster

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.monster import MonsterSpawnDeclaration
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
class MonstersComeAndGo:
    @classmethod
    def settle(
        cls, design: WorldDesign, facts: WorldFacts, world: WorldAggregates, lit_before: LightingOfSpots
    ) -> None:
        records = world.monster_spawn_records()
        for spawn in facts.nouns().all_monster_spawns():
            present_while = design.presence_of(spawn.spawn_id).present_while
            present = present_while.holds(facts, WorldTimePassing(facts.now()))
            if present and not records.is_in_world(spawn.spawn_id):
                cls._let_in(spawn, facts, world)
            elif not present and records.is_in_world(spawn.spawn_id):
                cls._send_away(spawn, facts, world, lit_before)

    @staticmethod
    def _let_in(spawn: MonsterSpawnDeclaration, facts: WorldFacts, world: WorldAggregates) -> None:
        nouns = facts.nouns()
        records = world.monster_spawn_records()
        records.note_spawned(spawn)
        for monster_id in records.in_world_from(spawn.spawn_id):
            monster = Monster.spawn(
                monster_id, spawn, nouns.monster_spec_of(spawn.spec), records.number_of(monster_id, nouns), facts.now()
            )
            world.bring_monster_into_world(monster)
            world.whereabouts().place(monster.body(), nouns.spot_of(spawn.home))

    @staticmethod
    def _send_away(
        spawn: MonsterSpawnDeclaration, facts: WorldFacts, world: WorldAggregates, lit_before: LightingOfSpots
    ) -> None:
        records = world.monster_spawn_records()
        for monster_id in records.in_world_from(spawn.spawn_id):
            monster = world.monster(monster_id)
            monster.leave_world(lit_before.as_lit(world.whereabouts().spot_of(monster.body())), facts.now())
            world.whereabouts().remove(monster.body())
            world.take_monster_out_of_world(monster_id)
        records.note_left(spawn.spawn_id)
