from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
from ai_rpg_world.game_world.domain.perception.salience import Notable
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts

_CALLER = "called_by"
_GATHERING = "gathering"
_MISSING = "missing"


@final
@dataclass(frozen=True)
class NoAnnouncementWithoutCaller:
    pass


@final
@dataclass(frozen=True)
class MissingAsHeard:
    listeners: frozenset[PersonId]
    named: frozenset[PersonId]
    listeners_are_missing: bool


@final
@dataclass(frozen=True)
class NoGathering:
    def placeholders(self) -> frozenset[str]:
        return frozenset()

    def requirements(self) -> Requirements:
        return Requirements.nothing()

    def missing_in(self, facts: WorldFacts, trigger: Trigger) -> frozenset[PersonId]:
        return frozenset()

    def heard_apart(self, missing: frozenset[PersonId], audience: frozenset[PersonId]) -> tuple[MissingAsHeard, ...]:
        return (MissingAsHeard(listeners=audience, named=frozenset(), listeners_are_missing=False),)

    def spliced_into(
        self,
        text: TextWithUnassignedPeople,
        people: Mapping[str, PersonId],
        heard: MissingAsHeard,
        name_separator: str,
    ) -> TextAboutPeople:
        return _about_written(text, people)


@final
@dataclass(frozen=True)
class Gathering:
    missing: PeopleSelection
    some_missing: TextWithUnassignedPeople
    none_missing: TextWithUnassignedPeople
    only_listener_missing: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        if self.some_missing.placeholders() != {_MISSING}:
            raise GroupDecisionTextPlaceholderException(
                f"when_started.gathering.some_missing must write {{{_MISSING}}} and no one else,"
                f" but writes {sorted(self.some_missing.placeholders())}"
            )
        for name, text in (("none_missing", self.none_missing), ("only_listener_missing", self.only_listener_missing)):
            if text.placeholders():
                raise GroupDecisionTextPlaceholderException(
                    f"when_started.gathering.{name} cannot name people, but writes {sorted(text.placeholders())}"
                )

    def placeholders(self) -> frozenset[str]:
        return frozenset({_GATHERING})

    def requirements(self) -> Requirements:
        return self.missing.requirements()

    def missing_in(self, facts: WorldFacts, trigger: Trigger) -> frozenset[PersonId]:
        return self.missing.select(facts, trigger)

    def heard_apart(self, missing: frozenset[PersonId], audience: frozenset[PersonId]) -> tuple[MissingAsHeard, ...]:
        # いない本人には自分の名前を聞かせない。「自分は死んだ」を記憶へ流さないため (D2542・D2547・D2556)
        others = audience - missing
        apart = tuple(
            MissingAsHeard(listeners=frozenset({person}), named=missing - {person}, listeners_are_missing=True)
            for person in sorted(audience & missing, key=lambda person: person.value)
        )
        if not others:
            return apart
        return (MissingAsHeard(listeners=others, named=missing, listeners_are_missing=False), *apart)

    def spliced_into(
        self,
        text: TextWithUnassignedPeople,
        people: Mapping[str, PersonId],
        heard: MissingAsHeard,
        name_separator: str,
    ) -> TextAboutPeople:
        told = self._told(heard, name_separator)
        return _about_written(text.with_text(_GATHERING, told.template), {**people, **told.people})

    def _told(self, heard: MissingAsHeard, name_separator: str) -> TextAboutPeople:
        if not heard.named:
            return (self.only_listener_missing if heard.listeners_are_missing else self.none_missing).about({})
        # 居場所や記録の並びに左右されず、毎回同じ順で名前が並ぶように id の順にする
        ordered = sorted(heard.named, key=lambda person: person.value)
        keys = [f"{_MISSING}_{i}" for i in range(1, len(ordered) + 1)]
        names = TextWithUnassignedPeople.literal(name_separator).template.join(f"{{{key}}}" for key in keys)
        return self.some_missing.with_text(_MISSING, TextWithUnassignedPeople(names)).about(dict(zip(keys, ordered)))


@final
@dataclass(frozen=True)
class GroupDecisionStartNotice:
    announcement: TextWithUnassignedPeople
    announcement_without_caller: TextWithUnassignedPeople | NoAnnouncementWithoutCaller
    gathering: Gathering | NoGathering = NoGathering()

    def __post_init__(self) -> None:
        gathering = self.gathering.placeholders()
        unknown = self.announcement.placeholders() - {_CALLER} - gathering
        if unknown:
            raise GroupDecisionTextPlaceholderException(
                f"when_started.announcement can only write {sorted({_CALLER} | gathering)}, but writes {sorted(unknown)}"
            )
        without = self.announcement_without_caller
        if isinstance(without, TextWithUnassignedPeople) and without.placeholders() - gathering:
            raise GroupDecisionTextPlaceholderException(
                "when_started.announcement_without_caller cannot name people,"
                f" but writes {sorted(without.placeholders() - gathering)}"
            )
        # 集まりを書いたのに文が {gathering} を書かなければ、死んだ人の名前が黙って届かない
        for name, text in (("announcement", self.announcement), ("announcement_without_caller", without)):
            if isinstance(text, TextWithUnassignedPeople) and not gathering <= text.placeholders():
                raise GroupDecisionTextPlaceholderException(
                    f"when_started.{name} must write {{{_GATHERING}}} when gathering is declared, got {text.template!r}"
                )

    def requirements(self) -> Requirements:
        # 呼んだ人を書いた文しか無ければ、行った人のいない出来事から始めたときに文を作れないので、読み込みで断る
        if self._needs_caller():
            return self.gathering.requirements().combined_with(
                replace(Requirements.nothing(), subjects=frozenset({SubjectKind.ACTOR}))
            )
        return self.gathering.requirements()

    def missing_in(self, facts: WorldFacts, trigger: Trigger) -> frozenset[PersonId]:
        return self.gathering.missing_in(facts, trigger)

    def announced(
        self,
        called_by: PersonId | NoActingPerson,
        missing: frozenset[PersonId],
        name_separator: str,
        audience: frozenset[PersonId],
        at: WorldTick,
    ) -> tuple[AnnouncementStimulus, ...]:
        return tuple(
            AnnouncementStimulus(
                audience=heard.listeners,
                text=self._text(called_by, heard, name_separator),
                salience=Notable(),
                kind=StimulusKindInDeliveryOrder.GROUP_DECISION_STARTED,
                at=at,
            )
            for heard in self.gathering.heard_apart(missing, audience)
        )

    def _text(
        self, called_by: PersonId | NoActingPerson, heard: MissingAsHeard, name_separator: str
    ) -> TextAboutPeople:
        without = self.announcement_without_caller
        if isinstance(called_by, PersonId):
            return self.gathering.spliced_into(self.announcement, {_CALLER: called_by}, heard, name_separator)
        if isinstance(without, TextWithUnassignedPeople):
            return self.gathering.spliced_into(without, {}, heard, name_separator)
        return self.gathering.spliced_into(self.announcement, {}, heard, name_separator)

    def _needs_caller(self) -> bool:
        return (
            isinstance(self.announcement_without_caller, NoAnnouncementWithoutCaller)
            and _CALLER in self.announcement.placeholders()
        )


def _about_written(text: TextWithUnassignedPeople, people: Mapping[str, PersonId]) -> TextAboutPeople:
    written = text.placeholders()
    return text.about({key: person for key, person in people.items() if key in written})
