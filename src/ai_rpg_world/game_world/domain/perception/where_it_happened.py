from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.whereabouts_exception import OccupantNotStandingOnSpotException
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.value_object import SpotId
from ai_rpg_world.game_world.domain.whereabouts.location import Location, NotAtSpot, TravelInProgress
from ai_rpg_world.game_world.domain.whereabouts.occupant import Occupant

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


@final
@dataclass(frozen=True)
class NotHeadingAnywhere:
    pass


@final
@dataclass(frozen=True)
class WhereItHappened:
    location: Location | NotAtSpot
    present: PeopleWhoWereThere

    @classmethod
    def to(cls, occupant: Occupant, facts: WorldFacts) -> WhereItHappened:
        return cls.seen_by(PeopleWhoWereThere.before_the_effect(facts), occupant, facts)

    @classmethod
    def seen_by(cls, present: PeopleWhoWereThere, occupant: Occupant, facts: WorldFacts) -> WhereItHappened:
        whereabouts = facts.whereabouts()
        location = whereabouts.location_of(occupant) if whereabouts.has_placed(occupant) else NotAtSpot()
        return cls(location=location, present=present)

    def spot(self) -> SpotId | NotAtSpot:
        # 移動の途中で倒れた体は、歩いていた区間の出発点に横たわる (D2687)
        return self.location if isinstance(self.location, NotAtSpot) else self.location.spot_last_stood_on()

    def spot_stood_on(self) -> SpotId:
        where = self.spot()
        if isinstance(where, NotAtSpot):
            raise OccupantNotStandingOnSpotException("it happened to someone who is not at any spot")
        return where

    def heading_for(self) -> SpotId | NotHeadingAnywhere:
        return self.location.route.destination if isinstance(self.location, TravelInProgress) else NotHeadingAnywhere()
