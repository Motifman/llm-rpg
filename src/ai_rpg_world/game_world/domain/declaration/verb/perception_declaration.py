from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import final

from ai_rpg_world.game_world.domain.action.manner import Manner, Openly
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.verb.happening_notice import AnnouncementTo
from ai_rpg_world.game_world.domain.declaration.verb.noticed_on_waking import NoticedOnWaking
from ai_rpg_world.game_world.domain.declaration.verb.sight_texts_declaration import SightTextsDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.exception.perception_exception import (
    AnnouncementNotDeliveredException,
    PerceptionTargetNotGivenException,
    SeenByNoOneNotAllowedException,
)
from ai_rpg_world.game_world.domain.people import NameInText
from ai_rpg_world.game_world.domain.perception import (
    Noise,
    NoTarget,
    Salience,
    SightStimulus,
    SightTarget,
    SoundSource,
    Stimulus,
)
from ai_rpg_world.game_world.domain.perception.people_present import PeoplePresent
from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonOccupant


@final
@dataclass(frozen=True)
class Silent:
    pass


@final
@dataclass(frozen=True)
class NoFailureWitness:
    pass


@final
@dataclass(frozen=True)
class SeenByNoOne:
    pass


@final
@dataclass(frozen=True)
class PerceptionDeclaration:
    witness: SightTextsDeclaration | SeenByNoOne
    target: SightTextsDeclaration | NoticedOnWaking | NoTarget
    sound: SoundDeclaration | Silent
    seen_in_dark: bool
    announcement: AnnouncementTo | NoAnnouncement
    on_failure: SightTextsDeclaration | NoFailureWitness
    salience: Salience

    def __post_init__(self) -> None:
        if isinstance(self.on_failure, SightTextsDeclaration):
            self.require_seen_by_someone("its failure is seen")

    def seen_at(
        self,
        where: SpotId,
        actor: PersonOccupant,
        names: Mapping[str, NameInText],
        at: WorldTick,
        *,
        target: PersonId | NoTarget,
        manner: Manner,
        source: SoundSource,
        present: PeoplePresent,
        withheld_from: frozenset[PersonId] = frozenset(),
    ) -> tuple[Stimulus, ...]:
        people = {"actor": actor.person} | ({"target": target} if isinstance(target, PersonId) else {})
        sights: tuple[Stimulus, ...] = (
            ()
            if isinstance(self.witness, SeenByNoOne)
            else (
                SightStimulus(
                    where=where,
                    target=self._sight_target(where, target, people, names),
                    witness=self.witness.about_named(people, names),
                    seen_in_dark=self.seen_in_dark,
                    manner=manner,
                    actor_departed=actor.is_departed(),
                    involved=tuple(people.values()),
                    salience=self.salience,
                    always_delivered=False,
                    at=at,
                    present=present,
                    withheld_from=withheld_from,
                    addressee=target,
                ),
            )
        )
        if isinstance(self.sound, Silent):
            return sights
        heard = self.sound.heard_at(where, people, names, source, self.salience, at)
        return (*sights, replace(heard, present=present, withheld_from=withheld_from, addressee=target))

    def seen_without_person_at(
        self,
        where: SpotId,
        names: Mapping[str, NameInText],
        at: WorldTick,
        made_by: MonsterId,
        target: PersonId | NoTarget = NoTarget(),
    ) -> tuple[Stimulus, ...]:
        people = {"target": target} if isinstance(target, PersonId) else {}
        sights: tuple[Stimulus, ...] = (
            ()
            if isinstance(self.witness, SeenByNoOne)
            else (
                SightStimulus(
                    where=where,
                    target=self._sight_target(where, target, people, names),
                    witness=self.witness.about_named(people, names),
                    seen_in_dark=self.seen_in_dark,
                    manner=Openly(),
                    actor_departed=False,
                    involved=tuple(people.values()),
                    salience=self.salience,
                    always_delivered=False,
                    at=at,
                    addressee=target,
                ),
            )
        )
        if isinstance(self.sound, Silent):
            return sights
        heard = self.sound.heard_at(where, people, names, Noise(), self.salience, at)
        return (*sights, replace(heard, made_by=made_by, addressee=target))

    def failure_seen_at(
        self,
        where: SpotId,
        actor: PersonOccupant,
        names: Mapping[str, NameInText],
        at: WorldTick,
        *,
        target: PersonId | NoTarget,
        manner: Manner,
    ) -> tuple[Stimulus, ...]:
        if isinstance(self.on_failure, NoFailureWitness):
            return ()
        people = {"actor": actor.person} | ({"target": target} if isinstance(target, PersonId) else {})
        # 失敗の文は見ていた人への文だけで、相手が見る文を持たない。相手にも見ていた人の文を届ける。
        return (
            SightStimulus(
                where=where,
                witness=self.on_failure.about_named(people, names),
                target=NoTarget(),
                seen_in_dark=self.seen_in_dark,
                manner=manner,
                actor_departed=actor.is_departed(),
                involved=tuple(people.values()),
                salience=self.salience,
                always_delivered=False,
                at=at,
                withheld_from=frozenset({actor.person}),
                addressee=target,
            ),
        )

    def _sight_target(
        self,
        where: SpotId,
        target: PersonId | NoTarget,
        people: Mapping[str, PersonId],
        names: Mapping[str, NameInText],
    ) -> SightTarget | NoTarget:
        if isinstance(self.target, NoTarget):
            return NoTarget()
        if not isinstance(target, PersonId):
            raise PerceptionTargetNotGivenException(
                f"the perception tells a target, but none is given at {where.value}"
            )
        return self.target.target_of(target, people, names)

    def require_seen_by_someone(self, why: str) -> None:
        if isinstance(self.witness, SeenByNoOne):
            raise SeenByNoOneNotAllowedException(f"witness cannot be unseen: {why}")

    def refuse_announcement(self, why: str) -> None:
        if not isinstance(self.announcement, NoAnnouncement):
            raise AnnouncementNotDeliveredException(
                f"the perception cannot announce: {why}; write the announcement in a happening's or reaction's notice"
            )

    def seen_by_no_one_flaws(self, location: DesignLocation, why: str) -> list[DesignFlaw]:
        if isinstance(self.witness, SeenByNoOne):
            return [DesignFlaw(location, f"witness cannot be unseen: {why}")]
        return []

    def requirements(self) -> Requirements:
        if isinstance(self.announcement, NoAnnouncement):
            return Requirements.nothing()
        return self.announcement.requirements()

    def placeholders(self) -> frozenset[str]:
        names: set[str] = set()
        for part in (self.witness, self.target, self.sound, self.on_failure):
            if isinstance(part, (SightTextsDeclaration, SoundDeclaration, NoticedOnWaking)):
                names |= part.placeholders()
        if isinstance(self.announcement, AnnouncementTo):
            names |= self.announcement.text.placeholders()
        return frozenset(names)
