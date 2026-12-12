from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
from ai_rpg_world.game_world.domain.perception.salience import Notable
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick

_CALLER = "called_by"


@final
@dataclass(frozen=True)
class NoAnnouncementWithoutCaller:
    pass


@final
@dataclass(frozen=True)
class GroupDecisionStartNotice:
    announcement: TextWithUnassignedPeople
    announcement_without_caller: TextWithUnassignedPeople | NoAnnouncementWithoutCaller

    def __post_init__(self) -> None:
        unknown = self.announcement.placeholders() - {_CALLER}
        if unknown:
            raise GroupDecisionTextPlaceholderException(
                f"when_started.announcement can only write {{{_CALLER}}}, but writes {sorted(unknown)}"
            )
        without = self.announcement_without_caller
        if isinstance(without, TextWithUnassignedPeople) and without.placeholders():
            raise GroupDecisionTextPlaceholderException(
                f"when_started.announcement_without_caller cannot name people, but writes {sorted(without.placeholders())}"
            )

    def requirements(self) -> Requirements:
        # 呼んだ人を書いた文しか無ければ、行った人のいない出来事から始めたときに文を作れないので、読み込みで断る
        if self._needs_caller():
            return replace(Requirements.nothing(), subjects=frozenset({SubjectKind.ACTOR}))
        return Requirements.nothing()

    def announced(
        self, called_by: PersonId | NoActingPerson, audience: frozenset[PersonId], at: WorldTick
    ) -> AnnouncementStimulus:
        return AnnouncementStimulus(audience=audience, text=self._text(called_by), salience=Notable(), at=at)

    def _text(self, called_by: PersonId | NoActingPerson) -> TextAboutPeople:
        without = self.announcement_without_caller
        if isinstance(called_by, PersonId):
            return self.announcement.about({_CALLER: called_by} if _CALLER in self.announcement.placeholders() else {})
        if isinstance(without, TextWithUnassignedPeople):
            return without.about({})
        return self.announcement.about({})

    def _needs_caller(self) -> bool:
        return (
            isinstance(self.announcement_without_caller, NoAnnouncementWithoutCaller)
            and _CALLER in self.announcement.placeholders()
        )
