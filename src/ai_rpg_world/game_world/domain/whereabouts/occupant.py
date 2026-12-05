from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId


@final
@dataclass(frozen=True)
class PersonBody:
    person: PersonId

    def is_departed(self) -> bool:
        return False

    def people_holding_items(self) -> tuple[PersonId, ...]:
        return (self.person,)

    def people_shown_surroundings_on_arrival(self) -> tuple[PersonId, ...]:
        return (self.person,)

    def people_seen_by_monsters(self) -> tuple[PersonId, ...]:
        return (self.person,)


@final
@dataclass(frozen=True)
class DepartedPerson:
    person: PersonId

    def is_departed(self) -> bool:
        return True

    def people_holding_items(self) -> tuple[PersonId, ...]:
        return ()

    def people_shown_surroundings_on_arrival(self) -> tuple[PersonId, ...]:
        return (self.person,)

    def people_seen_by_monsters(self) -> tuple[PersonId, ...]:
        return ()


@final
@dataclass(frozen=True)
class MonsterBody:
    monster: MonsterId

    def people_holding_items(self) -> tuple[PersonId, ...]:
        return ()

    def people_shown_surroundings_on_arrival(self) -> tuple[PersonId, ...]:
        return ()

    def people_seen_by_monsters(self) -> tuple[PersonId, ...]:
        return ()


PersonOccupant = PersonBody | DepartedPerson
Occupant = PersonBody | DepartedPerson | MonsterBody
