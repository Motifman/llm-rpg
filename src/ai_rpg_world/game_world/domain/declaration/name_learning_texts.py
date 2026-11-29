from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import UnfillableSceneTextException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople


@final
@dataclass(frozen=True)
class NameLearningTexts:
    learned: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        # {person} は名前を知る前の見え方、{name} は知ったあとの見え方で、同じ人を指す
        if self.learned.placeholders() != {"person", "name"}:
            raise UnfillableSceneTextException(
                f"NameLearningTexts.learned must write {{person}} and {{name}} and nothing else, got {self.learned.template!r}"
            )
