from __future__ import annotations

from dataclasses import dataclass, field
from typing import final

from ai_rpg_world.game_world.domain.exception.perception_exception import TargetNotInvolvedException
from ai_rpg_world.game_world.domain.lighting.lighting import Lighting
from ai_rpg_world.game_world.domain.lighting.sight_quality import SeesClearly, SeesShapes, SightQuality
from ai_rpg_world.game_world.domain.people.people_as_seen import PeopleAsSeen
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.perception.delivery_rank import DeliveryRank, Sense
from ai_rpg_world.game_world.domain.perception.light_seen_by import LightSeenBy, LightWhenTold
from ai_rpg_world.game_world.domain.perception.missed_notice import MissedNotice
from ai_rpg_world.game_world.domain.perception.no_target import NoTarget
from ai_rpg_world.game_world.domain.perception.not_noticed_later import NotNoticedLater
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.not_seen_in_dim import NotSeenInDim
from ai_rpg_world.game_world.domain.perception.not_seen_without_actor import NotSeenWithoutActor
from ai_rpg_world.game_world.domain.perception.people_present import PeoplePresent, WhoeverIsThere
from ai_rpg_world.game_world.domain.perception.perceiver import Perceiver
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDescription
from ai_rpg_world.game_world.domain.perception.perception_outcome import NotPerceived, Perceived, PerceptionOutcome
from ai_rpg_world.game_world.domain.perception.perception_senses import PerceptionSenses
from ai_rpg_world.game_world.domain.perception.salience import Salience
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.what_perceived_conveys import WhatPerceivedConveys
from ai_rpg_world.game_world.domain.sound.sounds_this_tick import NoMonsterListening, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick


@final
@dataclass(frozen=True)
class SightTexts:
    clear: TextAboutPeople
    dim: TextAboutPeople | NotSeenInDim
    unseen_actor: TextAboutPeople | NotSeenWithoutActor
    noticed_later: TextAboutPeople | NotNoticedLater

    def without_actor(self) -> SightTexts | NotSeenWithoutActor:
        if isinstance(self.unseen_actor, NotSeenWithoutActor):
            return NotSeenWithoutActor()
        return SightTexts(
            clear=self.unseen_actor,
            dim=self.unseen_actor,
            unseen_actor=self.unseen_actor,
            noticed_later=self.noticed_later,
        )


@final
@dataclass(frozen=True)
class SightTarget:
    person: PersonId
    texts: SightTexts

    def require_among(self, involved: tuple[PersonId, ...]) -> None:
        if self.person not in involved:
            raise TargetNotInvolvedException(
                f"target {self.person.value} is not among involved {[p.value for p in involved]}"
            )

    def texts_for(self, viewer: PersonId, witness: SightTexts) -> SightTexts:
        return self.texts if viewer == self.person else witness


@final
@dataclass(frozen=True)
class SightStimulus:
    where: SpotId
    witness: SightTexts
    target: SightTarget | NoTarget
    seen_in_dark: bool
    actor_departed: bool
    involved: tuple[PersonId, ...]
    salience: Salience
    kind: StimulusKindInDeliveryOrder
    at: WorldTick
    present: PeoplePresent = field(default_factory=WhoeverIsThere)
    light: LightSeenBy = field(default_factory=LightWhenTold)
    withheld_from: frozenset[PersonId] = frozenset()
    addressee: PersonId | NoTarget = field(default_factory=NoTarget)

    def __post_init__(self) -> None:
        self.target.require_among(self.involved)

    @property
    def counts_toward_one_per_person(self) -> bool:
        return True

    @property
    def always_delivered(self) -> bool:
        return self.kind.is_perceived_even_with_others()

    def leave_sound_in(self, sounds: SoundsThisTick | NoMonsterListening, senses: PerceptionSenses) -> None:
        pass

    def delivery_rank(self) -> DeliveryRank:
        return DeliveryRank.of(self.kind, Sense.SIGHT, self.salience)

    def most_it_can_convey(self) -> WhatPerceivedConveys:
        return WhatPerceivedConveys.WHAT_HAPPENED

    def described(self) -> StimulusDescription:
        return StimulusDescription(
            sense=Sense.SIGHT, text=self.witness.clear.template.template, where=self.where, addressed_to=frozenset()
        )

    def perceived_in(self, perceiver: Perceiver, senses: PerceptionSenses) -> PerceptionOutcome:
        if perceiver.person in self.withheld_from:
            return NotPerceived(NotPerceivedReason.OWN_ACT)
        return self.perceived_by(
            self.present.position(perceiver),
            self.light.lighting_at(self.where, senses),
            senses.view_for(perceiver.person),
        )

    def perceived_by(
        self,
        perceiver: Perceiver,
        lighting: Lighting,
        view: PeopleAsSeen,
    ) -> PerceptionOutcome:
        if not perceiver.is_at(self.where):
            return NotPerceived(NotPerceivedReason.ELSEWHERE)
        texts = self.target.texts_for(perceiver.person, self.witness)
        involved = perceiver.person in self.involved
        return perceiver.notices_surroundings(involved).outcome(
            when_aware=lambda: self._seen(perceiver, texts, lighting, view, involved),
            on_waking=lambda: MissedNotice.from_text(texts.noticed_later, view, self.at),
        )

    def _seen(
        self,
        perceiver: Perceiver,
        texts: SightTexts,
        lighting: Lighting,
        view: PeopleAsSeen,
        involved: bool,
    ) -> PerceptionOutcome:
        visible = texts if not self.actor_departed or perceiver.sees_departed_people() else texts.without_actor()
        if isinstance(visible, NotSeenWithoutActor):
            return NotPerceived(NotPerceivedReason.ACTOR_UNSEEN)
        sighting = _Sighting(
            stimulus=self,
            perceiver=perceiver,
            texts=visible,
            view=view,
            calls_attention=involved or self.salience.stands_out(),
        )
        return perceiver.sight_in(lighting).read(sighting)


@final
@dataclass(frozen=True)
class _Sighting:
    stimulus: SightStimulus
    perceiver: Perceiver
    texts: SightTexts
    view: PeopleAsSeen
    calls_attention: bool

    def when_clear(self) -> PerceptionOutcome:
        return self._seen_as(self.texts.clear.seen_by(self.view), SeesClearly())

    def when_shapes(self) -> PerceptionOutcome:
        if isinstance(self.texts.dim, NotSeenInDim):
            return NotPerceived(NotPerceivedReason.TOO_DARK)
        return self._seen_as(self.texts.dim.unidentified(), SeesShapes())

    def when_nothing(self) -> PerceptionOutcome:
        if self.stimulus.seen_in_dark:
            return self.when_shapes()
        return NotPerceived(NotPerceivedReason.TOO_DARK)

    def _seen_as(self, text: TextWithAssignedPeople, sight: SeesClearly | SeesShapes) -> PerceptionOutcome:
        return Perceived(
            perceiver=self.perceiver.person,
            text=text,
            quality=sight,
            happened_at=self.stimulus.at,
            calls_attention=self.calls_attention,
            addressed_to_perceiver=self.stimulus.addressee == self.perceiver.person,
            conveys=WhatPerceivedConveys.WHAT_HAPPENED,
        )
