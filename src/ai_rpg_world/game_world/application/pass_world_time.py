from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster.monsters_come_and_go import MonstersComeAndGo
from ai_rpg_world.game_world.domain.monster.what_monsters_sense_in_world import WhatMonstersSenseInWorld
from ai_rpg_world.game_world.domain.objects_and_items.items_running_out import ItemsRunningOut
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody


def pass_one_tick(session: WorldSession, design: WorldDesign) -> None:
    session.ending().admit_change()
    facts = session.facts()
    world = session.aggregates()
    clock = session.clock()
    clock.advance(facts.day_night())
    now = clock.now()
    # 1 tick の通路を行った人は進めると向こうに着いているので、出ていく姿と、移動していた人は、進める前に控える
    leaving = world.whereabouts().people_leaving()
    travelled = world.whereabouts().people_travelling()
    world.whereabouts().advance_travels(facts.passages().closed_passages(), now)
    rules = facts.rules()
    people_in_world = facts.outcomes().people_in_world()
    # 死んだ人が去った人として置かれるのは全員の体を進めたあとなので、途中で読むと、その人の居場所が無い
    present = PeopleWhoWereThere.before_the_effect(facts)
    life_states = {}
    for person in people_in_world:
        vitals = world.vitals(person)
        happened = WhereItHappened.seen_by(present, PersonBody(person), facts)
        vitals.pass_time(now, rules.death, rules.hunger, rules.fatigue, person in travelled, happened)
        life_states[person] = vitals.life_state()
        world.whereabouts().stop_travel_if_fallen(person, life_states[person])
    WorldCatchesUpWithDeaths.catch_up(life_states, facts, world)
    items = ItemsRunningOut(world)
    for person in people_in_world:
        items.run_out_carried_by(person, now)
    for spot in facts.nouns().all_spots():
        items.run_out_lying_at(spot.spot_id, now)
    facts.weather_declaration().pass_time_in(world, now, facts.random())
    MonstersComeAndGo.settle(design, facts, world)
    sounds = world.sounds_heard_by_monsters()
    sensed = WhatMonstersSenseInWorld(facts, sounds, leaving, design.ways_for_monsters(facts))
    for monster_id in world.monster_spawn_records().in_world():
        monster = world.monster(monster_id)
        here = world.whereabouts().spot_of(monster.body())
        monster.sense(here, sensed, now, WhereItHappened.to(monster.body(), facts))
        monster.next_move(here, sensed, now).carry_out(monster, facts, world)
    sounds.clear()
