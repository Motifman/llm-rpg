from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.people.person_ref import NoVisibleName, PersonRef
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.aggregate_readings import NamesKnownReading, PeopleRegisterReading
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


@final
@dataclass(frozen=True)
class PeopleSeenBy:
    viewer: PersonId
    register: PeopleRegisterReading
    name_tags: bool
    names_known: NamesKnownReading

    @classmethod
    def in_world(cls, viewer: PersonId, facts: WorldFacts) -> PeopleSeenBy:
        return cls(
            viewer=viewer,
            register=facts.people_register(),
            name_tags=facts.rules().name_tags,
            names_known=facts.names_known_by(viewer),
        )

    def ref_of(self, person: PersonId) -> PersonRef:
        return PersonRef(
            handle=self.register.handle_of(person),
            appearance=self.register.appearance_of(person),
            visible_name=self._visible_name_of(person),
        )

    def _visible_name_of(self, person: PersonId) -> DisplayName | NoVisibleName:
        if self.name_tags or self.names_known.knows(person):
            return self.register.name_of(person)
        return NoVisibleName()
