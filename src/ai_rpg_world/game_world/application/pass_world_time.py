from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import Monster
from ai_rpg_world.game_world.domain.monster.what_monsters_sense_in_world import WhatMonstersSenseInWorld
from ai_rpg_world.game_world.domain.objects_and_items.items_running_out import ItemsRunningOut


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
    outcomes = world.outcomes()
    life_states = {}
    for person in people_in_world:
        vitals = world.vitals(person)
        vitals.pass_time(now, rules.death, rules.hunger)
        life_states[person] = vitals.life_state()
        # 同じ確定の落ち着かせが世界の終わりを判定するので、確定のあとに動くハンドラでは間に合わない (D2512)
        outcomes.decide_if_dead(person, life_states[person])
        # 同じ確定の知覚の受け口が死んだ人を去った人として居場所から引くので、ハンドラで置くと間に合わない (D2531)
        world.whereabouts().place_departed_if_dead(person, life_states[person], rules.departed_persons_act)
    # 同じ確定の落ち着かせが票を締めるので、ハンドラで外すと死んだ人が選ばれる (D2527)
    for declaration in facts.nouns().all_group_decisions():
        world.group_decision(declaration).withdraw_people(life_states)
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
