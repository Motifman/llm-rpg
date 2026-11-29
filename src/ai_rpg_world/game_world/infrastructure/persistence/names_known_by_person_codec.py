from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.people.names_known_by_person import NamesKnownByPersonMemento
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import person_id_from_json
from ai_rpg_world.persistence.json_parts import distinct_items, exact_fields


@final
class NamesKnownByPersonCodec:
    kind = "names_known_by_person"
    version = 1
    memento_type = NamesKnownByPersonMemento

    def to_json(self, memento: NamesKnownByPersonMemento) -> object:
        return {"person": memento.person.value, "known": sorted(person.value for person in memento.known)}

    def from_json(self, raw: object) -> NamesKnownByPersonMemento:
        fields = exact_fields(raw, ("person", "known"))
        return NamesKnownByPersonMemento(
            person=person_id_from_json(fields["person"]),
            known=distinct_items(fields["known"], person_id_from_json),
        )
