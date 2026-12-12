from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.exception.action_argument_exception import (
    ArgumentWritesBreaksCandidateRowException,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.value_object import DisplayName
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName

# 何を書くかは【選べる操作】の行で「(details.x に…を書く)」と半角の括弧に入れて出るので、半角の括弧があると行の括弧が閉じ違う (#2476)
_BREAKS_CANDIDATE_ROW = ("(", ")")


def _refuse_breaking_the_candidate_row(writes: DisplayName) -> None:
    for character in _BREAKS_CANDIDATE_ROW:
        if character in writes.text:
            raise ArgumentWritesBreaksCandidateRowException(
                f"what to write for an argument must not contain {character!r}, "
                f"since it is shown inside ( ) in the candidate table; got {writes.text!r}"
            )


@final
@dataclass(frozen=True)
class TextArgument:
    writes: DisplayName

    def __post_init__(self) -> None:
        _refuse_breaking_the_candidate_row(self.writes)

    def accepts(self, value: TextArgumentValue | ItemInstanceId) -> bool:
        return isinstance(value, TextArgumentValue)


@final
@dataclass(frozen=True)
class ItemArgument:
    writes: DisplayName

    def __post_init__(self) -> None:
        _refuse_breaking_the_candidate_row(self.writes)

    def accepts(self, value: TextArgumentValue | ItemInstanceId) -> bool:
        return isinstance(value, ItemInstanceId)


@final
@dataclass(frozen=True)
class ArgumentDeclaration:
    name: ArgumentName
    kind: TextArgument | ItemArgument

    @property
    def writes(self) -> DisplayName:
        return self.kind.writes

    def accepts(self, value: TextArgumentValue | ItemInstanceId) -> bool:
        return self.kind.accepts(value)
