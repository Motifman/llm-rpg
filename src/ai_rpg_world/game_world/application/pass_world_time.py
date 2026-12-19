from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.lighting import LightingOfSpots
from ai_rpg_world.game_world.domain.monster.monsters_come_and_go import MonstersComeAndGo
from ai_rpg_world.game_world.domain.monster.what_monsters_sense_in_world import WhatMonstersSenseInWorld
from ai_rpg_world.game_world.domain.objects_and_items.items_running_out import ItemsRunningOut
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths


def pass_one_tick(session: WorldSession, design: WorldDesign) -> None:
    session.ending().admit_change()
    facts = session.facts()
    world = session.aggregates()
    clock = session.clock()
    # 獣が消えるときの見え方は、消える前の明るさで決める (D2602)
    lit_before = LightingOfSpots.at_this_moment(facts)
    clock.advance(facts.day_night())
    now = clock.now()
    # 獣が見るのは移動を進めたあとの居場所。1 tick の通路を行った人は進めると向こうに着いているので、出ていく姿は進める前に控える
    leaving = world.whereabouts().people_leaving()
    world.whereabouts().advance_travels(facts.passages().closed_passages(), now)
    rules = facts.rules()
    people_in_world = facts.outcomes().people_in_world()
    life_states = {}
    for person in people_in_world:
        vitals = world.vitals(person)
        vitals.pass_time(now, rules.death, rules.hunger)
        life_states[person] = vitals.life_state()
    WorldCatchesUpWithDeaths.catch_up(life_states, facts, world)
    items = ItemsRunningOut(world)
    for person in people_in_world:
        items.run_out_carried_by(person, now)
    for spot in facts.nouns().all_spots():
        items.run_out_lying_at(spot.spot_id, now)
    facts.weather_declaration().pass_time_in(world, now, facts.random())
    MonstersComeAndGo.settle(design, facts, world, lit_before)
    sounds = world.sounds_heard_by_monsters()
    sensed = WhatMonstersSenseInWorld(facts, sounds, leaving, design.ways_for_monsters(facts))
    for monster_id in world.monster_spawn_records().in_world():
        monster = world.monster(monster_id)
        here = world.whereabouts().spot_of(monster.body())
        monster.sense(here, sensed, now)
        monster.next_move(here, sensed, now).carry_out(monster, world, now)
    sounds.clear()
