from __future__ import annotations

from typing import Protocol, final

from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.value_object import PersonId


class NameLearnedReceiver(Protocol):
    def learned_name(self, knower: PersonId, known: PersonId) -> None: ...


@final
class TellNameLearnedHandler(EventHandler[PersonLearnedNameEvent]):
    def __init__(self, receiver: NameLearnedReceiver) -> None:
        self._receiver = receiver

    def handle(self, event: PersonLearnedNameEvent) -> None:
        self._receiver.learned_name(event.knower, event.known)
