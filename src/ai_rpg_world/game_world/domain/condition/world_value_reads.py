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
    PeopleNamesPlaceholderException,
    TextWhenEmptyBlankException,
    TextWhenEmptyMissingException,
    TextWhenEmptyNeverShownException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts

_NAMES = "names"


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

    def written_at(self, placeholder: str, facts: WorldFacts, trigger: Trigger) -> TextAboutPeople:
        return TextWithUnassignedPeople.literal(self.read_in(facts, trigger)).about({})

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

    def written_at(self, placeholder: str, facts: WorldFacts, trigger: Trigger) -> TextAboutPeople:
        return TextWithUnassignedPeople.literal(self.read_in(facts, trigger)).about({})

    def requirements(self) -> Requirements:
        return Requirements.nothing()


@final
@dataclass(frozen=True)
class PeopleNames:
    people: PeopleSelection
    written_as: TextWithUnassignedPeople
    when_empty: TextWhenEmpty
    separator: str

    def __post_init__(self) -> None:
        if self.written_as.placeholders() != {_NAMES}:
            raise PeopleNamesPlaceholderException(
                f"written_as must write {{{_NAMES}}} and no one else, got {self.written_as.template!r}"
            )

    def written_at(self, placeholder: str, facts: WorldFacts, trigger: Trigger) -> TextAboutPeople:
        # 居場所や記録の並びに左右されず、毎回同じ順で名前が並ぶように id の順にする
        ordered = sorted(self.people.select(facts, trigger), key=lambda person: person.value)
        if not ordered:
            return TextWithUnassignedPeople.literal(self.when_empty.text).about({})
        keys = [f"{placeholder}_{i}" for i in range(1, len(ordered) + 1)]
        names = TextWithUnassignedPeople.literal(self.separator).template.join(f"{{{key}}}" for key in keys)
        return self.written_as.with_text(_NAMES, TextWithUnassignedPeople(names)).about(dict(zip(keys, ordered)))

    def requirements(self) -> Requirements:
        return self.people.requirements()


WorldValueRead = PeopleCount | ObjectValue | PeopleNames
