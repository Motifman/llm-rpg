from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import final

from ai_rpg_world.game_world.domain.lighting.sight_quality import SeesClearly, SeesNothing, SightQuality
from ai_rpg_world.game_world.domain.people.people_as_seen import PeopleAsSeen
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.people.text_with_unassigned_people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.delivery_rank import DeliveryRank, Sense
from ai_rpg_world.game_world.domain.perception.missed_notice import MissedNotice
from ai_rpg_world.game_world.domain.perception.no_target import NoTarget
from ai_rpg_world.game_world.domain.perception.not_noticed_later import NotNoticedLater
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.people_present import PeoplePresent, WhoeverIsThere
from ai_rpg_world.game_world.domain.perception.perceived_quality import Told
from ai_rpg_world.game_world.domain.perception.perceiver import Perceiver
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDescription
from ai_rpg_world.game_world.domain.perception.perception_outcome import (
    NameLearned,
    NotPerceived,
    Perceived,
    PerceptionOutcome,
)
from ai_rpg_world.game_world.domain.perception.perception_senses import PerceptionSenses
from ai_rpg_world.game_world.domain.perception.salience import Salience
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.what_perceived_conveys import WhatPerceivedConveys
from ai_rpg_world.game_world.domain.sound.hearing_quality import (
    HearingQuality,
    HearsClearly,
    HearsFaintly,
    HearsMuffled,
    HearsNothing,
)
from ai_rpg_world.game_world.domain.sound.hearing_values import HearingValues
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.sound.sound_network import SoundReach
from ai_rpg_world.game_world.domain.sound.sounds_this_tick import MadeByNoMonster, NoMonsterListening, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId, SpotId, WorldTick


@final
@dataclass(frozen=True)
class NotWhispered:
    pass


@final
@dataclass(frozen=True)
class Introduction:
    speaker: PersonId
    learned: TextWithUnassignedPeople

    def names_learned_by(
        self, perceiver: Perceiver, origin: SpotId, sight: Callable[[], SightQuality], view: PeopleAsSeen, at: WorldTick
    ) -> tuple[NameLearned, ...]:
        if not _learns_name_of(self.speaker, perceiver, origin, sight, view):
            return ()
        return (_name_learned(self.speaker, self.learned, perceiver, view, at),)


@final
@dataclass(frozen=True)
class NameInWords:
    person: PersonId
    words: str
    learned: TextWithUnassignedPeople

    def names_learned_by(
        self, perceiver: Perceiver, origin: SpotId, sight: Callable[[], SightQuality], view: PeopleAsSeen, at: WorldTick
    ) -> tuple[NameLearned, ...]:
        if not _learns_name_of(self.person, perceiver, origin, sight, view):
            return ()
        if not view.knowing(self.person).ref_of(self.person).is_called_in(self.words):
            return ()
        return (_name_learned(self.person, self.learned, perceiver, view, at),)


def _learns_name_of(
    person: PersonId, perceiver: Perceiver, origin: SpotId, sight: Callable[[], SightQuality], view: PeopleAsSeen
) -> bool:
    # 名前を言う人も言われる人も見えていないと、聞こえた名前を誰に結び付けるか分からない。名前をもう知っていれば知ることは無い
    return not view.ref_of(person).is_named() and perceiver.is_at(origin) and isinstance(sight(), SeesClearly)


def _name_learned(
    person: PersonId, learned: TextWithUnassignedPeople, perceiver: Perceiver, view: PeopleAsSeen, at: WorldTick
) -> NameLearned:
    return NameLearned(
        known=person,
        notice=Perceived(
            perceiver=perceiver.person,
            text=learned.assign({"person": view.ref_of(person), "name": view.knowing(person).ref_of(person)}),
            quality=Told(),
            happened_at=at,
            calls_attention=False,
            addressed_to_perceiver=False,
            conveys=WhatPerceivedConveys.WHAT_HAPPENED,
        ),
    )


@final
@dataclass(frozen=True)
class Voice:
    whispered_to: PersonId | NotWhispered
    reveals_names: tuple[Introduction | NameInWords, ...] = ()

    def heard_by(
        self, perceiver: Perceiver, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues
    ) -> HearingQuality:
        if isinstance(self.whispered_to, NotWhispered):
            return perceiver.hears(origin, loudness, reach, values)
        if not perceiver.is_at(origin):
            return HearsNothing()
        return HearsClearly() if perceiver.person == self.whispered_to else HearsFaintly()

    def unheard_by(
        self, perceiver: Perceiver, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues
    ) -> NotPerceived:
        if isinstance(self.whispered_to, NotWhispered) or perceiver.is_at(origin):
            return perceiver.unheard(origin, loudness, reach, values)
        return perceiver.out_of_earshot()

    def clear_text(self, clear: TextAboutPeople, view: PeopleAsSeen) -> TextWithAssignedPeople:
        return clear.seen_by(view)

    def conveys_when_clear(self) -> WhatPerceivedConveys:
        return WhatPerceivedConveys.WHAT_WAS_SAID

    def names_learned_by(
        self, perceiver: Perceiver, origin: SpotId, sight: Callable[[], SightQuality], view: PeopleAsSeen, at: WorldTick
    ) -> tuple[NameLearned, ...]:
        return tuple(
            learned
            for revealed in self.reveals_names
            for learned in revealed.names_learned_by(perceiver, origin, sight, view, at)
        )


@final
@dataclass(frozen=True)
class Noise:
    def heard_by(
        self, perceiver: Perceiver, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues
    ) -> HearingQuality:
        return perceiver.hears(origin, loudness, reach, values)

    def unheard_by(
        self, perceiver: Perceiver, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues
    ) -> NotPerceived:
        return perceiver.unheard(origin, loudness, reach, values)

    def clear_text(self, clear: TextAboutPeople, view: PeopleAsSeen) -> TextWithAssignedPeople:
        return clear.unidentified()

    def conveys_when_clear(self) -> WhatPerceivedConveys:
        return WhatPerceivedConveys.WHAT_HAPPENED

    def names_learned_by(
        self, perceiver: Perceiver, origin: SpotId, sight: Callable[[], SightQuality], view: PeopleAsSeen, at: WorldTick
    ) -> tuple[NameLearned, ...]:
        return ()


SoundSource = Voice | Noise


@final
@dataclass(frozen=True)
class SoundStimulus:
    origin: SpotId
    loudness: Loudness
    clear: TextAboutPeople
    muffled: TextAboutPeople
    noticed_later: TextAboutPeople | NotNoticedLater
    source: SoundSource
    involved: tuple[PersonId, ...]
    salience: Salience
    kind: StimulusKindInDeliveryOrder
    at: WorldTick
    present: PeoplePresent = field(default_factory=WhoeverIsThere)
    withheld_from: frozenset[PersonId] = frozenset()
    addressee: PersonId | NoTarget = field(default_factory=NoTarget)
    made_by: MonsterId | MadeByNoMonster = field(default_factory=MadeByNoMonster)

    @property
    def counts_toward_one_per_person(self) -> bool:
        return True

    @property
    def always_delivered(self) -> bool:
        return False

    def leave_sound_in(self, sounds: SoundsThisTick | NoMonsterListening, senses: PerceptionSenses) -> None:
        # 人に届けるのと同じ届く範囲を書く。届き方の計算を人とモンスターで 2 か所に分けないため
        sounds.note(self.origin, senses.reach_of(self.origin, self.loudness), self.at, self.made_by)

    def delivery_rank(self) -> DeliveryRank:
        return DeliveryRank.of(self.kind, Sense.SOUND, self.salience)

    def most_it_can_convey(self) -> WhatPerceivedConveys:
        return self.source.conveys_when_clear()

    def described(self) -> StimulusDescription:
        return StimulusDescription(
            sense=Sense.SOUND, text=self.clear.template.template, where=self.origin, addressed_to=frozenset()
        )

    def perceived_in(self, perceiver: Perceiver, senses: PerceptionSenses) -> PerceptionOutcome:
        if perceiver.person in self.withheld_from:
            return NotPerceived(NotPerceivedReason.OWN_ACT)
        positioned = self.present.position(perceiver)
        return self.perceived_by(
            positioned,
            senses.reach_of(self.origin, self.loudness),
            senses.hearing(),
            senses.view_for(perceiver.person),
            sight=lambda: positioned.sight_in(senses.lighting_at(self.origin)),
        )

    def perceived_by(
        self,
        perceiver: Perceiver,
        reach: SoundReach,
        values: HearingValues,
        view: PeopleAsSeen,
        sight: Callable[[], SightQuality] = SeesNothing,
    ) -> PerceptionOutcome:
        hearing = _Hearing(stimulus=self, perceiver=perceiver, view=view, reach=reach, values=values, sight=sight)
        return self.source.heard_by(perceiver, self.origin, self.loudness, reach, values).read(hearing)


@final
@dataclass(frozen=True)
class _Hearing:
    stimulus: SoundStimulus
    perceiver: Perceiver
    view: PeopleAsSeen
    reach: SoundReach
    values: HearingValues
    sight: Callable[[], SightQuality]

    def when_clear(self) -> PerceptionOutcome:
        stimulus = self.stimulus
        return self._reached(
            lambda: stimulus.source.clear_text(stimulus.clear, self.view),
            HearsClearly(),
            stands_out=True,
            conveys=stimulus.source.conveys_when_clear(),
            names_learned=stimulus.source.names_learned_by(
                self.perceiver, stimulus.origin, self.sight, self.view, stimulus.at
            ),
        )

    def when_muffled(self) -> PerceptionOutcome:
        return self._reached(
            self.stimulus.muffled.unidentified,
            HearsMuffled(),
            stands_out=True,
            conveys=WhatPerceivedConveys.WHAT_HAPPENED,
        )

    def when_faint(self) -> PerceptionOutcome:
        return self._reached(
            self.stimulus.muffled.unidentified,
            HearsFaintly(),
            stands_out=False,
            conveys=WhatPerceivedConveys.WHAT_HAPPENED,
        )

    def when_nothing(self) -> PerceptionOutcome:
        stimulus = self.stimulus
        return stimulus.source.unheard_by(self.perceiver, stimulus.origin, stimulus.loudness, self.reach, self.values)

    def _reached(
        self,
        text: Callable[[], TextWithAssignedPeople],
        quality: HearsClearly | HearsMuffled | HearsFaintly,
        stands_out: bool,
        conveys: WhatPerceivedConveys,
        names_learned: tuple[NameLearned, ...] = (),
    ) -> PerceptionOutcome:
        stimulus, perceiver = self.stimulus, self.perceiver
        involved = perceiver.person in stimulus.involved
        return perceiver.notices_surroundings(involved).outcome(
            when_aware=lambda: Perceived(
                perceiver=perceiver.person,
                text=text(),
                quality=quality,
                happened_at=stimulus.at,
                # かすかに聞こえただけのものは、関わっていても目立っても、考え直す目安にしない。
                calls_attention=stands_out and (involved or stimulus.salience.stands_out()),
                addressed_to_perceiver=stimulus.addressee == perceiver.person,
                conveys=conveys,
                names_learned=names_learned,
            ),
            on_waking=lambda: MissedNotice.from_text(stimulus.noticed_later, self.view, stimulus.at),
        )
