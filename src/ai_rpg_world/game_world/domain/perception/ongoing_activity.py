from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.person import Busy
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonOccupant

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTexts


@final
@dataclass(frozen=True)
class OngoingActivity:
    text: TextAboutPeople
    until: WorldTick

    @classmethod
    def of(
        cls, person: PersonId, occupant: PersonOccupant, facts: WorldFacts, action_texts: ActionTexts
    ) -> OngoingActivity | None:
        now = facts.now()
        travel = facts.whereabouts().travel_of(occupant)
        if travel is not None:
            nouns = facts.nouns()
            text = action_texts.ongoing_of(ActionTextKey.TRAVEL).about_named(
                {"actor": person},
                {
                    "origin": nouns.spot_of(travel.route.start).name,
                    "destination": nouns.spot_of(travel.route.destination).name,
                },
            )
            return cls(text, travel.arrives_at(now))
        busy = facts.vitals(person).doing_at(now)
        if not isinstance(busy, Busy):
            return None
        return cls(busy.doing, busy.until)
