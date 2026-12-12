from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.failure_texts import names_a_person, placeholder_requirements
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.world_value_reads import WorldValueRead
from ai_rpg_world.game_world.domain.exception.condition_exception import (
    UnknownPersonPlaceholderException,
    UnusedWorldValueReadException,
    WorldValueReadNamedAsPersonException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


@final
@dataclass(frozen=True)
class WorldValueInText:
    text: str


@final
@dataclass(frozen=True)
class TextWithWorldValues:
    text: TextWithUnassignedPeople
    reads: Mapping[str, WorldValueRead] = field(default_factory=dict)

    def __post_init__(self) -> None:
        template = self.text.template
        named_as_people = sorted(name for name in self.reads if names_a_person(name))
        if named_as_people:
            raise WorldValueReadNamedAsPersonException(
                f"reads {named_as_people} in {template!r} take names that stand for people; rename them"
            )
        unused = sorted(set(self.reads) - self.text.placeholders())
        if unused:
            raise UnusedWorldValueReadException(f"reads {unused} have no {{...}} in {template!r}")
        undeclared = sorted(
            hole for hole in self.text.placeholders() if hole not in self.reads and not names_a_person(hole)
        )
        if undeclared:
            raise UnknownPersonPlaceholderException(
                f"{undeclared} in {template!r} are neither reads nor people; declare them under reads"
            )
        object.__setattr__(self, "reads", MappingProxyType(dict(self.reads)))

    @classmethod
    def plain(cls, text: TextWithUnassignedPeople) -> TextWithWorldValues:
        return cls(text=text)

    def read_in(self, facts: WorldFacts, trigger: Trigger) -> TextWithUnassignedPeople:
        return self.text.with_names(
            {name: WorldValueInText(read.read_in(facts, trigger)) for name, read in self.reads.items()}
        )

    def read_as_letters(self, facts: WorldFacts, trigger: Trigger) -> str:
        return self.read_in(facts, trigger).template.format()

    def requirements(self) -> Requirements:
        people = self.text.with_names({name: WorldValueInText(name) for name in self.reads})
        reads = Requirements.nothing()
        for read in self.reads.values():
            reads = reads.combined_with(read.requirements())
        return placeholder_requirements(people).combined_with(reads)
