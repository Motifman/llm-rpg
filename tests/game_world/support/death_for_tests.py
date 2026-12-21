from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody


def die_with_the_world_caught_up(session: WorldSession, person: PersonId) -> None:
    # 確定のたびに死んだ人の辻褄を確かめるので (#2532)、準備で死なせるときも、時間の経過と同じく結末・去った人・投票を同じ確定で追いつかせる
    facts = session.facts()
    world = session.aggregates()
    rules = facts.rules()
    vitals = world.vitals(person)
    vitals.take_damage(
        Damage(999), facts.now(), WorldHappening(), happened=WhereItHappened.to(PersonBody(person), facts)
    )
    vitals.pass_time(
        facts.now() + rules.death.grace,
        rules.death,
        rules.hunger,
        rules.fatigue,
        travelled=False,
        happened=WhereItHappened.to(PersonBody(person), facts),
    )
    WorldCatchesUpWithDeaths.catch_up({person: vitals.life_state()}, facts, world)
