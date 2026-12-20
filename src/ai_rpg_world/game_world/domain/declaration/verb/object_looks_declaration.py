from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.trigger import LookingAround
from ai_rpg_world.game_world.domain.condition.condition import Condition
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.condition.world_value_reads import PeopleNames
from ai_rpg_world.game_world.domain.exception.condition_exception import PeopleNamesInObjectLookException
from ai_rpg_world.game_world.domain.value_object import DescriptionText, ObjectId


@final
@dataclass(frozen=True)
class NoLook:
    pass


@final
@dataclass(frozen=True)
class ObjectLook:
    when: Condition
    text: TextWithWorldValues

    def __post_init__(self) -> None:
        # 物の見え方は文字だけで組み、見る人ごとに人の名前を当てるところが無い
        if any(isinstance(read, PeopleNames) for read in self.text.reads.values()):
            raise PeopleNamesInObjectLookException(f"looks cannot name people, got {self.text.text.template!r}")


@final
@dataclass(frozen=True)
class ObjectLooksDeclaration:
    object_id: ObjectId
    looks: tuple[ObjectLook, ...]

    def look_now(self, facts: WorldFacts) -> DescriptionText | NoLook:
        looking_around = LookingAround(facts.now())
        for look in self.looks:
            if look.when.holds(facts, looking_around):
                return DescriptionText(look.text.read_as_letters(facts, looking_around))
        return NoLook()
