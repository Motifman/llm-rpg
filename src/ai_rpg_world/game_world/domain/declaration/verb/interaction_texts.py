from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import final

from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    InteractionTextMissingException,
    UnfilledNameInInteractionTextException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople


class InteractionTextKey(Enum):
    WITH_OBJECT = ("interact_with_object", ("object",), False)
    WITH_CARRIED_ITEM = ("interact_with_carried_item", ("item",), False)
    WITH_PERSON = ("interact_with_person", (), True)
    WITH_SOMEONE_IN_THE_DARK = ("interact_with_someone_in_the_dark", (), False)

    def __init__(self, written_as: str, names_of_things: tuple[str, ...], has_target: bool) -> None:
        self.written_as = written_as
        self.nameable = frozenset({*names_of_things, "how", "actor", *(("target",) if has_target else ())})


# 操作の記録は、行えたかどうかではなく選んだ操作の名前を書く。行えたか断られたかは、続けて届く文で分かる
@final
@dataclass(frozen=True)
class InteractionTexts:
    chosen: Mapping[InteractionTextKey, TextWithUnassignedPeople]
    ongoing: Mapping[InteractionTextKey, TextWithUnassignedPeople]

    def __post_init__(self) -> None:
        missing = sorted(f"{key.written_as}.chosen" for key in InteractionTextKey if key not in self.chosen)
        missing += sorted(f"{key.written_as}.ongoing" for key in InteractionTextKey if key not in self.ongoing)
        if missing:
            raise InteractionTextMissingException(f"interaction texts lack {missing}")
        for key, text in (*self.chosen.items(), *self.ongoing.items()):
            unfilled = sorted(text.placeholders() - key.nameable)
            if unfilled:
                raise UnfilledNameInInteractionTextException(
                    f"the {key.written_as} text can name only {sorted(key.nameable)}, but names {unfilled}"
                )
        object.__setattr__(self, "chosen", MappingProxyType(dict(self.chosen)))
        object.__setattr__(self, "ongoing", MappingProxyType(dict(self.ongoing)))

    def chosen_of(self, key: InteractionTextKey) -> TextWithUnassignedPeople:
        return self.chosen[key]

    def ongoing_of(self, key: InteractionTextKey) -> TextWithUnassignedPeople:
        return self.ongoing[key]
