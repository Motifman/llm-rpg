from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.memory_turn import MemoryTurnMemento
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_int


@final
class MemoryTurnCodec:
    kind = "memory_turn"
    version = 1
    memento_type = MemoryTurnMemento

    def to_json(self, memento: MemoryTurnMemento) -> object:
        return {"being_id": memento.being_id.value, "turn": memento.turn}

    def from_json(self, raw: object) -> MemoryTurnMemento:
        fields = exact_fields(raw, ("being_id", "turn"))
        return MemoryTurnMemento(being_id=being_id_from_json(fields["being_id"]), turn=json_int(fields["turn"]))
