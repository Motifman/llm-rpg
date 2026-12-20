from __future__ import annotations

from typing import TYPE_CHECKING

from ai_rpg_world.game_world.domain.person.person_vitals_events import PersonDiedEvent, PersonFellEvent
from ai_rpg_world.game_world.domain.value_object import PersonId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


def fell_midway(person: PersonId, world: WorldAggregates) -> bool:
    # 生死の値を効果の始めと比べると、起こされて同じ tick に倒れ直した人を、前から倒れていた人と取り違える。
    # 出たイベントで見れば、小さな範囲の巻き戻しで倒れたことが無くなったときも合う (#2604)
    fell = any(
        isinstance(event, (PersonFellEvent, PersonDiedEvent)) and event.person == person
        for event in world.events_in_this_effect()
    )
    return fell and not world.vitals(person).can_act()


def died_midway(person: PersonId, world: WorldAggregates) -> bool:
    return fell_midway(person, world) and world.vitals(person).is_dead()
