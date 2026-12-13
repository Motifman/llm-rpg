from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId


def die_with_the_world_caught_up(session: WorldSession, person: PersonId) -> None:
    # 確定のたびに死んだ人の辻褄を確かめるので (#2532)、準備で死なせるときも、時間の経過と同じく結末・去った人・投票を同じ確定で追いつかせる
    facts = session.facts()
    world = session.aggregates()
    rules = facts.rules()
    vitals = world.vitals(person)
    vitals.take_damage(Damage(999), facts.now(), WorldHappening())
    vitals.pass_time(facts.now() + rules.death.grace, rules.death, rules.hunger)
    world.outcomes().decide_if_dead(person, vitals.life_state())
    world.whereabouts().place_departed_if_dead(person, vitals.life_state(), rules.departed_persons_act)
    for declaration in facts.nouns().all_group_decisions():
        world.group_decision(declaration).withdraw_person(person, vitals.life_state())
