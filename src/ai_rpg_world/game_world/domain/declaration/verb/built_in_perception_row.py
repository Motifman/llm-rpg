from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import NotBuiltInActionPerceptionException
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind

_ACTOR = "actor"
_TARGET = "target"


@final
@dataclass(frozen=True)
class BuiltInPerceptionRow:
    name: str
    has_target: bool
    target_is_down: bool
    names_of_things: frozenset[str]

    @classmethod
    def of_kind(cls, kind: ActionKind) -> BuiltInPerceptionRow:
        if kind not in _ROW_OF_KIND:
            raise NotBuiltInActionPerceptionException(f"{kind.name} is not perceived through the built-in table")
        return _ROW_OF_KIND[kind]

    @classmethod
    def kinds(cls) -> frozenset[ActionKind]:
        return frozenset(_ROW_OF_KIND)

    @classmethod
    def whisper(cls) -> BuiltInPerceptionRow:
        return _WHISPER

    @classmethod
    def speak(cls) -> BuiltInPerceptionRow:
        return _SPEAK

    @classmethod
    def shout(cls) -> BuiltInPerceptionRow:
        return _SHOUT

    @classmethod
    def speak_to(cls) -> BuiltInPerceptionRow:
        return _SPEAK_TO

    @classmethod
    def shout_to(cls) -> BuiltInPerceptionRow:
        return _SHOUT_TO

    @classmethod
    def arrival(cls) -> BuiltInPerceptionRow:
        return _ARRIVAL

    @classmethod
    def introduction_with_words(cls) -> BuiltInPerceptionRow:
        return _INTRODUCTION_WITH_WORDS

    @property
    def nameable(self) -> frozenset[str]:
        people = {_ACTOR, _TARGET} if self.has_target else {_ACTOR}
        return self.names_of_things | people


_ROW_OF_KIND: Mapping[ActionKind, BuiltInPerceptionRow] = {
    kind: BuiltInPerceptionRow(
        name=kind.name,
        has_target=has_target,
        target_is_down=kind is ActionKind.TEND,
        names_of_things=frozenset(names_of_things),
    )
    for kind, has_target, names_of_things in (
        (ActionKind.TRAVEL, False, {"destination", "passage"}),
        (ActionKind.HAND_OVER, True, {"item"}),
        (ActionKind.TEND, True, set()),
        (ActionKind.PICK_UP, False, {"item"}),
        (ActionKind.DROP, False, {"item"}),
        (ActionKind.USE_ITEM, False, {"item"}),
        (ActionKind.HOLD, False, {"item"}),
        (ActionKind.PUT_AWAY, False, {"item"}),
        (ActionKind.LISTEN, False, set()),
        (ActionKind.WAIT, False, set()),
        (ActionKind.SEARCH, False, set()),
        (ActionKind.CAST_BALLOT, False, set()),
        (ActionKind.INTRODUCE_SELF, False, set()),
        (ActionKind.ATTACK_MONSTER, False, {"monster"}),
    )
}
_INTRODUCTION_WITH_WORDS = BuiltInPerceptionRow(
    name="introduce_self_with_words", target_is_down=False, has_target=False, names_of_things=frozenset({"speech"})
)
_WHISPER = BuiltInPerceptionRow(
    name="whisper", target_is_down=False, has_target=True, names_of_things=frozenset({"speech"})
)
_SPEAK = BuiltInPerceptionRow(
    name="speak", target_is_down=False, has_target=False, names_of_things=frozenset({"speech"})
)
_SHOUT = BuiltInPerceptionRow(
    name="shout", target_is_down=False, has_target=False, names_of_things=frozenset({"speech"})
)
_SPEAK_TO = BuiltInPerceptionRow(
    name="speak_to", target_is_down=False, has_target=True, names_of_things=frozenset({"speech"})
)
_SHOUT_TO = BuiltInPerceptionRow(
    name="shout_to", target_is_down=False, has_target=True, names_of_things=frozenset({"speech"})
)
_ARRIVAL = BuiltInPerceptionRow(
    name="arrival",
    target_is_down=False,
    has_target=False,
    names_of_things=frozenset({"origin", "passage", "destination"}),
)
