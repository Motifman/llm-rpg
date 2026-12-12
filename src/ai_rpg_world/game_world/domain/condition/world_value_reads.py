from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    CountValue,
    NothingWritten,
    ObjectStateKeyDeclaration,
    StockValue,
    WrittenText,
)
from ai_rpg_world.game_world.domain.exception.condition_exception import (
    ObjectValueWithoutWordsException,
    TextWhenEmptyBlankException,
    TextWhenEmptyMissingException,
    TextWhenEmptyNeverShownException,
)

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


@final
@dataclass(frozen=True)
class TextWhenEmpty:
    text: str

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise TextWhenEmptyBlankException("when_empty must be non-blank text")


@final
@dataclass(frozen=True)
class NoTextWhenEmpty:
    pass


@final
@dataclass(frozen=True)
class PeopleCount:
    people: PeopleSelection

    def read_in(self, facts: WorldFacts, trigger: Trigger) -> str:
        return str(len(self.people.select(facts, trigger)))

    def requirements(self) -> Requirements:
        return self.people.requirements()


@final
@dataclass(frozen=True)
class ObjectValue:
    key: ObjectStateKeyDeclaration
    when_empty: TextWhenEmpty | NoTextWhenEmpty

    def __post_init__(self) -> None:
        named = f"{self.key.object_id.value}.{self.key.key.value}"
        kind = self.key.kind
        if not (kind.holds_count() or kind.holds_stock() or kind.holds_written_text()):
            # 旗と選択肢の値は内部の名前しか持たず、差し込むとエージェントに内部の名前が見える
            raise ObjectValueWithoutWordsException(
                f"{named} holds a value with no words to put in text; write looks for each value instead"
            )
        if kind.holds_written_text() and isinstance(self.when_empty, NoTextWhenEmpty):
            raise TextWhenEmptyMissingException(f"{named} can be empty, so reading it needs when_empty")
        if not kind.holds_written_text() and isinstance(self.when_empty, TextWhenEmpty):
            raise TextWhenEmptyNeverShownException(f"{named} always has a value, so when_empty is never shown")

    def read_in(self, facts: WorldFacts, trigger: Trigger) -> str:
        match facts.object_state(self.key.object_id).value_of(self.key, facts.now()), self.when_empty:
            case CountValue(count=count) | StockValue(amount=count), _:
                return str(count.value)
            case WrittenText(body=body), _:
                return body.value
            case NothingWritten(), TextWhenEmpty(text=text):
                return text
        raise ObjectValueWithoutWordsException(f"{self.key.object_id.value}.{self.key.key.value} has no words now")

    def requirements(self) -> Requirements:
        return Requirements.nothing()


WorldValueRead = PeopleCount | ObjectValue
