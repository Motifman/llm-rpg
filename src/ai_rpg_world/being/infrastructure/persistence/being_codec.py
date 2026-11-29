from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.being import BeingMemento
from ai_rpg_world.being.infrastructure.persistence.being_json import (
    attachment_from_json,
    attachment_to_json,
    being_id_from_json,
    persona_from_json,
    persona_to_json,
)
from ai_rpg_world.persistence.json_parts import exact_fields, optional_from_json


@final
class BeingCodec:
    kind = "being"
    version = 1
    memento_type = BeingMemento

    def to_json(self, memento: BeingMemento) -> object:
        return {
            "being_id": memento.being_id.value,
            "persona": persona_to_json(memento.persona),
            "attachment": None if memento.attachment is None else attachment_to_json(memento.attachment),
        }

    def from_json(self, raw: object) -> BeingMemento:
        fields = exact_fields(raw, ("being_id", "persona", "attachment"))
        return BeingMemento(
            being_id=being_id_from_json(fields["being_id"]),
            persona=persona_from_json(fields["persona"]),
            attachment=optional_from_json(fields["attachment"], attachment_from_json),
        )
