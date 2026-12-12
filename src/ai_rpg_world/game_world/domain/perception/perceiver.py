from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

from typing_extensions import assert_never

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.exception.perception_exception import DeadPersonCannotPerceiveAsLivingException
from ai_rpg_world.game_world.domain.lighting.lighting import Lighting
from ai_rpg_world.game_world.domain.lighting.sight_quality import SeesClearly, SeesNothing, SightQuality
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.nothing_in_view import NothingInView
from ai_rpg_world.game_world.domain.perception.perception_outcome import NotPerceived
from ai_rpg_world.game_world.domain.perception.surroundings_awareness import (
    Aware,
    AwareOnWaking,
    SurroundingsAwareness,
    Unaware,
)
from ai_rpg_world.game_world.domain.person.life_state import Alive, Down
from ai_rpg_world.game_world.domain.sound.hearing_quality import HearingQuality, HearsClearly, HearsNothing
from ai_rpg_world.game_world.domain.sound.hearing_values import HearingValues
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.sound.sound_network import NotReached, SoundReach
from ai_rpg_world.game_world.domain.value_object import PersonId, Probability, SpotId
from ai_rpg_world.game_world.domain.whereabouts.location import AtSpot, Location, TravelInProgress


@final
@dataclass(frozen=True)
class LivingPerceiver:
    person: PersonId
    life: Alive | Down
    location: Location
    attentive: bool

    def __post_init__(self) -> None:
        if not isinstance(self.life, (Alive, Down)):
            raise DeadPersonCannotPerceiveAsLivingException(
                f"{self.person.value} is not alive or down, got {self.life!r}"
            )

    def perceives_from(self) -> Location | None:
        return self.location

    def placed_at(self, location: Location) -> Perceiver:
        return replace(self, location=location)

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness:
        if isinstance(self.life, Alive):
            return Aware()
        return AwareOnWaking() if involved else Unaware()

    def takes_announcement(self, reaches_who_left_the_world: bool) -> bool:
        return True

    def feels_body_of(self, person: PersonId) -> bool:
        return self.person == person

    def is_at(self, spot: SpotId) -> bool:
        return self.location.is_at(spot)

    def sight_in(self, lighting: Lighting) -> SightQuality:
        return lighting.sight()

    def sight_into_next_spot(self, lighting: Lighting) -> SightQuality:
        return lighting.sight_from_next_spot()

    def sees_departed_people(self) -> bool:
        return False

    def spot_in_view(self) -> SpotId | NothingInView:
        if isinstance(self.life, Down):
            return NothingInView()
        return _spot_in_view(self.location)

    def notices_stealthy_act(self, chance: Probability, attentive_bonus: Probability, random: RandomSource) -> bool:
        if self.attentive:
            chance = chance + attentive_bonus
        return random.next_fraction() < chance.value

    def hears(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> HearingQuality:
        return values.quality(self.location.sound_level_from(origin, loudness, reach, values), self.attentive)

    def unheard(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> NotPerceived:
        if isinstance(self.location.sound_level_from(origin, loudness, reach, values), NotReached):
            return self.out_of_earshot()
        return NotPerceived(NotPerceivedReason.TOO_QUIET)

    def out_of_earshot(self) -> NotPerceived:
        return NotPerceived(NotPerceivedReason.OUT_OF_EARSHOT)


@final
@dataclass(frozen=True)
class DepartedPerceiver:
    person: PersonId
    location: Location

    def perceives_from(self) -> Location | None:
        return self.location

    def placed_at(self, location: Location) -> Perceiver:
        return replace(self, location=location)

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness:
        return Aware()

    def takes_announcement(self, reaches_who_left_the_world: bool) -> bool:
        return True

    def feels_body_of(self, person: PersonId) -> bool:
        return False

    def is_at(self, spot: SpotId) -> bool:
        return self.location.is_at(spot)

    def sight_in(self, lighting: Lighting) -> SightQuality:
        return SeesClearly()

    def sight_into_next_spot(self, lighting: Lighting) -> SightQuality:
        return SeesClearly()

    def sees_departed_people(self) -> bool:
        return True

    def spot_in_view(self) -> SpotId | NothingInView:
        return _spot_in_view(self.location)

    def notices_stealthy_act(self, chance: Probability, attentive_bonus: Probability, random: RandomSource) -> bool:
        return True

    def hears(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> HearingQuality:
        if isinstance(self.location.sound_level_from(origin, loudness, reach, values), NotReached):
            return HearsNothing()
        return HearsClearly()

    def unheard(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> NotPerceived:
        return self.out_of_earshot()

    def out_of_earshot(self) -> NotPerceived:
        return NotPerceived(NotPerceivedReason.OUT_OF_EARSHOT)


@final
@dataclass(frozen=True)
class DeadPerceiver:
    person: PersonId

    def perceives_from(self) -> Location | None:
        return None

    def placed_at(self, location: Location) -> Perceiver:
        return PersonGoneFromThePlace(person=self.person, location=location, gone_because=NotPerceivedReason.DEAD)

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness:
        return Unaware(because=NotPerceivedReason.DEAD)

    def takes_announcement(self, reaches_who_left_the_world: bool) -> bool:
        return True

    def feels_body_of(self, person: PersonId) -> bool:
        return False

    def is_at(self, spot: SpotId) -> bool:
        return False

    def sight_in(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sight_into_next_spot(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sees_departed_people(self) -> bool:
        return False

    def spot_in_view(self) -> SpotId | NothingInView:
        return NothingInView()

    def notices_stealthy_act(self, chance: Probability, attentive_bonus: Probability, random: RandomSource) -> bool:
        return False

    def hears(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> HearingQuality:
        return HearsNothing()

    def unheard(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> NotPerceived:
        return self.out_of_earshot()

    def out_of_earshot(self) -> NotPerceived:
        # 居場所が無いので、どこで鳴っても届く見込みは無かった。記録に並べない (D2206)。
        return NotPerceived(NotPerceivedReason.ELSEWHERE)


@final
@dataclass(frozen=True)
class PersonWhoLeftTheWorld:
    person: PersonId
    life: Alive | Down

    def perceives_from(self) -> Location | None:
        return None

    def placed_at(self, location: Location) -> Perceiver:
        return PersonGoneFromThePlace(
            person=self.person, location=location, gone_because=NotPerceivedReason.LEFT_THE_WORLD
        )

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness:
        if isinstance(self.life, Alive):
            return Aware()
        return AwareOnWaking() if involved else Unaware()

    def takes_announcement(self, reaches_who_left_the_world: bool) -> bool:
        return reaches_who_left_the_world

    def feels_body_of(self, person: PersonId) -> bool:
        return False

    def is_at(self, spot: SpotId) -> bool:
        return False

    def sight_in(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sight_into_next_spot(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sees_departed_people(self) -> bool:
        return False

    def spot_in_view(self) -> SpotId | NothingInView:
        return NothingInView()

    def notices_stealthy_act(self, chance: Probability, attentive_bonus: Probability, random: RandomSource) -> bool:
        return False

    def hears(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> HearingQuality:
        return HearsNothing()

    def unheard(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> NotPerceived:
        return self.out_of_earshot()

    def out_of_earshot(self) -> NotPerceived:
        return NotPerceived(NotPerceivedReason.ELSEWHERE)


@final
@dataclass(frozen=True)
class PersonGoneFromThePlace:
    person: PersonId
    location: Location
    gone_because: NotPerceivedReason

    def perceives_from(self) -> Location | None:
        return None

    def placed_at(self, location: Location) -> Perceiver:
        return replace(self, location=location)

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness:
        return Unaware(because=self.gone_because)

    def takes_announcement(self, reaches_who_left_the_world: bool) -> bool:
        return False

    def feels_body_of(self, person: PersonId) -> bool:
        return False

    def is_at(self, spot: SpotId) -> bool:
        return self.location.is_at(spot)

    def sight_in(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sight_into_next_spot(self, lighting: Lighting) -> SightQuality:
        return SeesNothing()

    def sees_departed_people(self) -> bool:
        return False

    def spot_in_view(self) -> SpotId | NothingInView:
        return NothingInView()

    def notices_stealthy_act(self, chance: Probability, attentive_bonus: Probability, random: RandomSource) -> bool:
        return False

    def hears(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> HearingQuality:
        return HearsNothing()

    def unheard(self, origin: SpotId, loudness: Loudness, reach: SoundReach, values: HearingValues) -> NotPerceived:
        if isinstance(self.location.sound_level_from(origin, loudness, reach, values), NotReached):
            return self.out_of_earshot()
        return NotPerceived(self.gone_because)

    def out_of_earshot(self) -> NotPerceived:
        return NotPerceived(NotPerceivedReason.OUT_OF_EARSHOT)


def _spot_in_view(location: Location) -> SpotId | NothingInView:
    match location:
        case AtSpot(spot=spot):
            return spot
        case TravelInProgress():
            return NothingInView()
        case _:
            assert_never(location)


Perceiver = LivingPerceiver | DepartedPerceiver | DeadPerceiver | PersonWhoLeftTheWorld | PersonGoneFromThePlace
