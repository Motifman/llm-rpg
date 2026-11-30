from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId

_LISTENER = "listener"
_UNNAMED = DisplayName("相手")


@final
@dataclass(frozen=True)
class UnnamedListener:
    pass


@final
@dataclass(frozen=True)
class ListenerGone:
    listener: PersonId

    def reason(self) -> TextAboutPeople:
        return _about(self.listener, "{listener}はもう去っていた")


@final
@dataclass(frozen=True)
class ListenerUnseenInTheDark:
    listener: PersonId | UnnamedListener

    def reason(self) -> TextAboutPeople:
        return _about(self.listener, "暗くて{listener}の姿は見えなかった")


@final
@dataclass(frozen=True)
class ListenerNotFound:
    listener: PersonId | UnnamedListener

    def reason(self) -> TextAboutPeople:
        return _about(self.listener, "{listener}は見当たらなかった")


UnfoundListener = ListenerGone | ListenerUnseenInTheDark | ListenerNotFound


def _about(listener: PersonId | UnnamedListener, template: str) -> TextAboutPeople:
    text = TextWithUnassignedPeople(template)
    if isinstance(listener, PersonId):
        return text.about({_LISTENER: listener})
    return text.about_named({}, {_LISTENER: _UNNAMED})
