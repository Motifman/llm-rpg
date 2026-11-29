from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.persona import Persona


@dataclass(frozen=True)
class PrepareBeingCommand:
    being_id: BeingId
    persona_fields: Mapping[str, object]


class PrepareBeing:
    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: PrepareBeingCommand) -> None:
        being = Being(command.being_id, Persona.from_fields(command.persona_fields))
        self._scope.run(lambda session: session.beings().add_if_absent(being))


__all__ = ["PrepareBeing", "PrepareBeingCommand"]
