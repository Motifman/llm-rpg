from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import final

from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    ActionTextMissingException,
    UnfilledNameInActionTextException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople


class ActionTextKey(Enum):
    TRAVEL = ("travel", ("origin", "destination"), False)
    WHISPER = ("whisper", ("speech",), True)
    SPEAK = ("speak", ("speech",), False)
    SPEAK_TO = ("speak_to", ("speech",), True)
    SHOUT = ("shout", ("speech",), False)
    SHOUT_TO = ("shout_to", ("speech",), True)
    INTRODUCE_SELF = ("introduce_self", (), False)
    INTRODUCE_SELF_WITH_WORDS = ("introduce_self_with_words", ("speech",), False)
    LISTEN = ("listen", (), False)
    WAIT = ("wait", (), False)
    TEND = ("tend", (), True)
    HAND_OVER = ("hand_over", ("item",), True)
    PICK_UP = ("pick_up", ("item",), False)
    DROP = ("drop", ("item",), False)
    SEARCH = ("search", (), False)
    USE_ITEM = ("use_item", ("item",), False)
    HOLD = ("hold", ("item",), False)
    PUT_AWAY = ("put_away", ("item",), False)
    CAST_BALLOT = ("cast_ballot", (), False)
    VOTE_FOR = ("vote_for", (), True)
    ENTER_SECTION = ("enter_section", ("section",), False)
    LEAVE_SECTION = ("leave_section", ("section",), False)
    ATTACK_MONSTER = ("attack_monster", ("monster",), False)

    def __init__(self, written_as: str, names_of_things: tuple[str, ...], has_target: bool) -> None:
        self.written_as = written_as
        self.nameable = frozenset({*names_of_things, "actor", *(("target",) if has_target else ())})
        # 断られた移動は出発していないので、出発した場所を書けない
        self.nameable_when_refused = self.nameable - {"origin"}


@final
@dataclass(frozen=True)
class ActionTexts:
    summaries: Mapping[ActionTextKey, TextWithUnassignedPeople]
    ongoing: Mapping[ActionTextKey, TextWithUnassignedPeople]
    refused_summaries: Mapping[ActionTextKey, TextWithUnassignedPeople]

    def __post_init__(self) -> None:
        missing = sorted(key.written_as for key in ActionTextKey if key not in self.summaries)
        missing += sorted(
            f"{key.written_as}.refused_summary" for key in ActionTextKey if key not in self.refused_summaries
        )
        missing += sorted(f"{key.written_as}.ongoing" for key in ActionTextKey if key not in self.ongoing)
        if missing:
            raise ActionTextMissingException(f"action texts lack {missing}")
        written = (
            *((key, text, key.nameable) for key, text in (*self.summaries.items(), *self.ongoing.items())),
            *((key, text, key.nameable_when_refused) for key, text in self.refused_summaries.items()),
        )
        for key, text, nameable in written:
            unfilled = sorted(text.placeholders() - nameable)
            if unfilled:
                raise UnfilledNameInActionTextException(
                    f"the {key.written_as} text can name only {sorted(nameable)}, but names {unfilled}"
                )
        object.__setattr__(self, "summaries", MappingProxyType(dict(self.summaries)))
        object.__setattr__(self, "ongoing", MappingProxyType(dict(self.ongoing)))
        object.__setattr__(self, "refused_summaries", MappingProxyType(dict(self.refused_summaries)))

    def summary_of(self, key: ActionTextKey) -> TextWithUnassignedPeople:
        return self.summaries[key]

    def ongoing_of(self, key: ActionTextKey) -> TextWithUnassignedPeople:
        return self.ongoing[key]

    def refused_summary_of(self, key: ActionTextKey) -> TextWithUnassignedPeople:
        return self.refused_summaries[key]
