from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import UnfillableSceneTextException
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople


@final
@dataclass(frozen=True)
class SearchTexts:
    nothing_found: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        if self.nothing_found.placeholders():
            raise UnfillableSceneTextException(
                f"SearchTexts.nothing_found must name no one, got {self.nothing_found.template!r}"
            )

    def nothing_found_noticed(self) -> TextAboutPeople:
        return self.nothing_found.about({})
