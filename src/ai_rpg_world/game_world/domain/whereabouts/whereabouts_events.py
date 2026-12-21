from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.domain.value_object import PassageId, PersonId, SpotId, SpotSectionId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import Location
from ai_rpg_world.game_world.domain.whereabouts.occupant import Occupant
from ai_rpg_world.game_world.domain.whereabouts.route import Route

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.verb.seen_arriving import SeenArriving
    from ai_rpg_world.game_world.domain.people import NameInText
    from ai_rpg_world.game_world.domain.perception import Stimulus
    from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonOccupant


@final
@dataclass(frozen=True)
class NotSeenArriving:
    def seen_at(
        self, where: SpotId, arriving: PersonOccupant, destination: NameInText, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return ()


@final
@dataclass(frozen=True)
class Teleported:
    seen_arriving: SeenArriving | NotSeenArriving


@final
@dataclass(frozen=True)
class CameThrough:
    spot: SpotId
    passage: PassageId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantPlacedEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    spot: SpotId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantRemovedEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    last_location: Location


@final
@dataclass(frozen=True, kw_only=True)
class TravelStartedEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    route: Route


@final
@dataclass(frozen=True, kw_only=True)
class OccupantLeftSpotEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    spot: SpotId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantEnteredSpotEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    spot: SpotId
    origin: CameThrough | Teleported
    at: WorldTick


@final
@dataclass(frozen=True, kw_only=True)
class TravelBlockedEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    passage: PassageId
    stopped_at: SpotId


@final
@dataclass(frozen=True, kw_only=True)
class TravellerFellEvent(DomainEvent):
    world_id: WorldId
    person: PersonId
    stopped_at: SpotId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantTeleportedEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    before: Location
    after: SpotId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantEnteredSectionEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    section: SpotSectionId


@final
@dataclass(frozen=True, kw_only=True)
class OccupantLeftSectionEvent(DomainEvent):
    world_id: WorldId
    occupant: Occupant
    section: SpotSectionId


WhereaboutsEvent = (
    OccupantPlacedEvent
    | OccupantRemovedEvent
    | TravelStartedEvent
    | OccupantLeftSpotEvent
    | OccupantEnteredSpotEvent
    | TravelBlockedEvent
    | TravellerFellEvent
    | OccupantTeleportedEvent
    | OccupantEnteredSectionEvent
    | OccupantLeftSectionEvent
)
