from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import Monster
from ai_rpg_world.game_world.domain.monster.what_monsters_sense_in_world import WhatMonstersSenseInWorld
from ai_rpg_world.game_world.domain.objects_and_items.items_running_out import ItemsRunningOut


@final
@dataclass(frozen=True)
class PassWorldTimeCommand:
    pass


@final
class PassWorldTime:
    def __init__(self, scope: CommandScope, design: WorldDesign) -> None:
        self._scope = scope
        self._design = design

    def __call__(self, command: PassWorldTimeCommand) -> None:
        self._scope.run(lambda session: pass_one_tick(session, self._design))


def pass_one_tick(session: WorldSession, design: WorldDesign) -> None:
    session.ending().admit_change()
    facts = session.facts()
    world = session.aggregates()
    clock = session.clock()
    clock.advance(facts.day_night())
    now = clock.now()
    # 獣が見るのは移動を進めたあとの居場所。1 tick の通路を行った人は進めると向こうに着いているので、出ていく姿は進める前に控える
    leaving = world.whereabouts().people_leaving()
    world.whereabouts().advance_travels(facts.passages().closed_passages(), now)
    rules = facts.rules()
    people_in_world = facts.outcomes().people_in_world()
    for person in people_in_world:
        world.vitals(person).pass_time(now, rules.death, rules.hunger)
    items = ItemsRunningOut(world)
    for person in people_in_world:
        items.run_out_carried_by(person, now)
    for spot in facts.nouns().all_spots():
        items.run_out_lying_at(spot.spot_id, now)
    facts.weather_declaration().pass_time_in(world, now, facts.random())
    sounds = world.sounds_heard_by_monsters()
    sensed = WhatMonstersSenseInWorld(facts, sounds, leaving, design.ways_for_monsters(facts))
    for monster_id in Monster.ids_in_spawn_order(facts.nouns()):
        monster = world.monster(monster_id)
        here = world.whereabouts().spot_of(monster.body())
        monster.sense(here, sensed, now)
        monster.next_move(here, sensed, now).carry_out(monster, world, now)
    sounds.clear()
