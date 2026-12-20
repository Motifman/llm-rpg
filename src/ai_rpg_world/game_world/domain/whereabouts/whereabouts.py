from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import AggregateRoot, new_event_stamp
from ai_rpg_world.game_world.domain.declaration.object_and_item.object_declaration import ObjectDeclaration
from ai_rpg_world.game_world.domain.declaration.spot import NoCapacity, SpotDeclaration, SpotSectionDeclaration
from ai_rpg_world.game_world.domain.exception.game_world_exception import require_distinct_memento_keys
from ai_rpg_world.game_world.domain.exception.whereabouts_exception import (
    OccupantAlreadyInSectionException,
    OccupantAlreadyPlacedException,
    OccupantNotAtRouteStartException,
    OccupantNotAtSectionSpotException,
    OccupantNotInSectionException,
    OccupantNotPlacedException,
    OccupantNotStandingOnSpotException,
    OccupantNotTravellingException,
    SectionFullException,
)
from ai_rpg_world.game_world.domain.person.life_state import Dead, LifeState
from ai_rpg_world.game_world.domain.value_object import (
    PassageId,
    PersonId,
    SpotId,
    SpotSectionId,
    Ticks,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.location import (
    AtSpot,
    Location,
    NotAtSpot,
    OpenArea,
    TravelInProgress,
    TravelPosition,
)
from ai_rpg_world.game_world.domain.whereabouts.occupant import DepartedPerson, Occupant, PersonBody
from ai_rpg_world.game_world.domain.whereabouts.route import Route
from ai_rpg_world.game_world.domain.whereabouts.whereabouts_events import (
    CameThrough,
    NotSeenArriving,
    OccupantEnteredSectionEvent,
    OccupantEnteredSpotEvent,
    OccupantLeftSectionEvent,
    OccupantLeftSpotEvent,
    OccupantPlacedEvent,
    OccupantRemovedEvent,
    OccupantTeleportedEvent,
    Teleported,
    TravelBlockedEvent,
    TravelCancelledEvent,
    TravelStartedEvent,
    WhereaboutsEvent,
)

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
    from ai_rpg_world.game_world.domain.declaration.verb.seen_arriving import SeenArriving


@final
@dataclass(frozen=True)
class OccupantLocation:
    occupant: Occupant
    location: AtSpot | TravelPosition


@final
@dataclass(frozen=True)
class PersonLeaving:
    person: PersonId
    left: SpotId
    toward: SpotId


@final
@dataclass(frozen=True)
class WhereaboutsMemento:
    world_id: WorldId
    # 集合の走査順は文字列のハッシュの種で run ごとに変わるので、置いた順を保つ (#2429)
    locations: tuple[OccupantLocation, ...]

    def __post_init__(self) -> None:
        require_distinct_memento_keys(
            [entry.occupant for entry in self.locations],
            f"world {self.world_id.value} has an occupant at two locations",
        )


class Whereabouts(AggregateRoot[WhereaboutsEvent]):
    def __init__(self, world_id: WorldId, locations: Mapping[Occupant, Location]) -> None:
        super().__init__()
        self._world_id = world_id
        self._locations = dict(locations)

    @classmethod
    def start(cls, world_id: WorldId) -> Whereabouts:
        return cls(world_id, {})

    @classmethod
    def from_memento(cls, memento: WhereaboutsMemento, nouns: DeclaredNouns) -> Whereabouts:
        return cls(memento.world_id, {entry.occupant: _resumed(entry.location, nouns) for entry in memento.locations})

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> WhereaboutsMemento:
        return WhereaboutsMemento(
            world_id=self._world_id,
            locations=tuple(
                OccupantLocation(occupant, location.position() if isinstance(location, TravelInProgress) else location)
                for occupant, location in self._locations.items()
            ),
        )

    def place(self, occupant: Occupant, spot: SpotDeclaration) -> None:
        self._place_at(occupant, spot.spot_id)

    def place_departed_if_dead(self, person: PersonId, life_state: LifeState, departed_persons_act: bool) -> None:
        if not departed_persons_act or not isinstance(life_state, Dead) or DepartedPerson(person) in self._locations:
            return
        body = self.location_of(PersonBody(person))
        # 区画の外に置くのは、去った人が定員に数えられ、体と同じ満員の区画に入れなくなるのを避けるため。
        # 移動の途中なら、通路が閉じたときや取りやめたときと同じく、今の区間の出発点に置く。
        self._place_at(DepartedPerson(person), body.spot if isinstance(body, AtSpot) else body.departed_from)

    def _place_at(self, occupant: Occupant, spot: SpotId) -> None:
        if occupant in self._locations:
            raise OccupantAlreadyPlacedException(f"{occupant} is already in {self._world_id.value}")
        self._locations[occupant] = AtSpot(spot=spot, section=OpenArea())
        self.add_event(OccupantPlacedEvent(**new_event_stamp(), world_id=self._world_id, occupant=occupant, spot=spot))

    def remove(self, occupant: Occupant) -> None:
        last_location = self.location_of(occupant)
        del self._locations[occupant]
        self.add_event(
            OccupantRemovedEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, last_location=last_location
            )
        )

    def start_travel(self, occupant: Occupant, route: Route) -> None:
        location = self._locations.get(occupant)
        if not isinstance(location, AtSpot) or location.spot != route.start:
            raise OccupantNotAtRouteStartException(f"{occupant} is not at {route.start.value!r}")
        self._leave_section_if_inside(occupant, location)
        self._locations[occupant] = TravelInProgress(
            route=route,
            passage_index=0,
            ticks_left_on_passage=route.passages[0].travel_ticks,
            departed_from=route.start,
        )
        self.add_event(TravelStartedEvent(**new_event_stamp(), world_id=self._world_id, occupant=occupant, route=route))
        self.add_event(
            OccupantLeftSpotEvent(**new_event_stamp(), world_id=self._world_id, occupant=occupant, spot=route.start)
        )

    def advance_travels(self, closed_passages: frozenset[PassageId], now: WorldTick) -> None:
        for occupant, location in list(self._locations.items()):
            if isinstance(location, TravelInProgress):
                self._advance(occupant, location, closed_passages, now)

    def cancel_travel(self, occupant: Occupant, now: WorldTick) -> None:
        location = self._locations.get(occupant)
        if not isinstance(location, TravelInProgress):
            raise OccupantNotTravellingException(f"{occupant} is not travelling")
        self._stop_at(occupant, location.departed_from)
        self.add_event(
            TravelCancelledEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, returned_to=location.departed_from
            )
        )
        self._announce_arrival(
            occupant,
            location.departed_from,
            CameThrough(
                spot=location.route.end_of_passage(location.passage_index),
                passage=location.route.passages[location.passage_index].passage_id,
            ),
            now,
        )

    def teleport(
        self,
        occupant: Occupant,
        spot: SpotDeclaration,
        now: WorldTick,
        seen_arriving: SeenArriving | NotSeenArriving = NotSeenArriving(),
    ) -> None:
        before = self.location_of(occupant)
        if isinstance(before, AtSpot):
            self._leave_section_if_inside(occupant, before)
        self._stop_at(occupant, spot.spot_id)
        self.add_event(
            OccupantTeleportedEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, before=before, after=spot.spot_id
            )
        )
        self._announce_arrival(occupant, spot.spot_id, Teleported(seen_arriving), now)

    def enter_section(
        self, occupant: Occupant, section: SpotSectionDeclaration, not_counted: frozenset[PersonId]
    ) -> None:
        location = self._locations.get(occupant)
        if not isinstance(location, AtSpot) or location.spot != section.spot_id:
            raise OccupantNotAtSectionSpotException(f"{occupant} is not at {section.spot_id.value!r}")
        if location.section == section.section_id:
            raise OccupantAlreadyInSectionException(f"{occupant} is already in {section.section_id.value}")
        if self._is_full(section, not_counted):
            raise SectionFullException(f"{section.section_id.value} has no room for {occupant}")
        self._leave_section_if_inside(occupant, location)
        self._locations[occupant] = AtSpot(spot=section.spot_id, section=section.section_id)
        self.add_event(
            OccupantEnteredSectionEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, section=section.section_id
            )
        )

    def leave_section(self, occupant: Occupant) -> None:
        location = self._locations.get(occupant)
        if not isinstance(location, AtSpot) or isinstance(location.section, OpenArea):
            raise OccupantNotInSectionException(f"{occupant} is not in any section")
        self._leave_section_if_inside(occupant, location)

    def people_leaving(self) -> tuple[PersonLeaving, ...]:
        return tuple(
            PersonLeaving(person, location.departed_from, location.route.end_of_passage(location.passage_index))
            for occupant, location in self._locations.items()
            if isinstance(location, TravelInProgress)
            for person in occupant.people_seen_by_monsters()
        )

    def people_travelling(self) -> frozenset[PersonId]:
        return frozenset(
            occupant.person
            for occupant, location in self._locations.items()
            if isinstance(occupant, PersonBody) and isinstance(location, TravelInProgress)
        )

    def has_placed(self, occupant: Occupant) -> bool:
        return occupant in self._locations

    def location_of(self, occupant: Occupant) -> Location:
        if occupant not in self._locations:
            raise OccupantNotPlacedException(f"{occupant} is not in {self._world_id.value}")
        return self._locations[occupant]

    def occupants_at(self, spot: SpotDeclaration) -> tuple[Occupant, ...]:
        return tuple(occupant for occupant in self._locations if self._spot_of(occupant) == spot.spot_id)

    def sections_of_occupants_at(self, spot: SpotDeclaration) -> Mapping[Occupant, SpotSectionId | OpenArea]:
        return {
            occupant: location.section
            for occupant, location in self._locations.items()
            if isinstance(location, AtSpot) and location.spot == spot.spot_id
        }

    def spot_of(self, occupant: Occupant) -> SpotId | NotAtSpot:
        spot = self._spot_of(occupant)
        return NotAtSpot() if spot is None else spot

    def spot_standing_on(self, occupant: Occupant) -> SpotId:
        spot = self._spot_of(occupant)
        if spot is None:
            raise OccupantNotStandingOnSpotException(f"{occupant} is not standing on any spot")
        return spot

    def are_together(self, actor: Occupant, target: Occupant) -> bool:
        here = self._spot_of(actor)
        return here is not None and here == self._spot_of(target)

    def is_at(self, occupant: Occupant, spot: SpotDeclaration) -> bool:
        return self._spot_of(occupant) == spot.spot_id

    def is_travelling(self, occupant: Occupant) -> bool:
        return isinstance(self._locations.get(occupant), TravelInProgress)

    def travel_of(self, occupant: Occupant) -> TravelInProgress | None:
        location = self._locations.get(occupant)
        return location if isinstance(location, TravelInProgress) else None

    def is_in_section(self, occupant: Occupant, section: SpotSectionDeclaration) -> bool:
        return self._locations.get(occupant) == AtSpot(spot=section.spot_id, section=section.section_id)

    def can_reach(
        self, occupant: Occupant, obj: ObjectDeclaration, sections: tuple[SpotSectionDeclaration, ...]
    ) -> bool:
        enclosing = [section for section in sections if obj.object_id in section.reachable_objects]
        if enclosing:
            return any(self.is_in_section(occupant, section) for section in enclosing)
        return self._spot_of(occupant) == obj.spot_id

    def _advance(
        self, occupant: Occupant, travel: TravelInProgress, closed_passages: frozenset[PassageId], now: WorldTick
    ) -> None:
        route = travel.route
        passage_index = travel.passage_index
        ticks_left = travel.ticks_left_on_passage.value
        departed_from = travel.departed_from
        # 区間を 1 つも歩き切らずに出発点へ戻る人は、歩いていた区間の向こうの端から来たように見える。
        came_from = CameThrough(route.end_of_passage(passage_index), route.passages[passage_index].passage_id)
        spare = 1
        while True:
            passage_id = route.passages[passage_index].passage_id
            if passage_id in closed_passages:
                self._stop_at(occupant, departed_from)
                self.add_event(
                    TravelBlockedEvent(
                        **new_event_stamp(),
                        world_id=self._world_id,
                        occupant=occupant,
                        passage=passage_id,
                        stopped_at=departed_from,
                    )
                )
                self._announce_arrival(occupant, departed_from, came_from, now)
                return
            if ticks_left > spare:
                self._locations[occupant] = TravelInProgress(
                    route=route,
                    passage_index=passage_index,
                    ticks_left_on_passage=Ticks(ticks_left - spare),
                    departed_from=departed_from,
                )
                return
            spare -= ticks_left
            came_from = CameThrough(departed_from, passage_id)
            departed_from = route.end_of_passage(passage_index)
            if passage_index + 1 == len(route.passages):
                self._stop_at(occupant, departed_from)
                self._announce_arrival(occupant, departed_from, came_from, now)
                return
            passage_index += 1
            ticks_left = route.passages[passage_index].travel_ticks.value

    def _is_full(self, section: SpotSectionDeclaration, not_counted: frozenset[PersonId]) -> bool:
        if isinstance(section.capacity, NoCapacity):
            return False
        inside = AtSpot(spot=section.spot_id, section=section.section_id)
        counted = sum(
            1
            for occupant, location in self._locations.items()
            if location == inside and not (isinstance(occupant, PersonBody) and occupant.person in not_counted)
        )
        return counted >= section.capacity.value

    def _leave_section_if_inside(self, occupant: Occupant, location: AtSpot) -> None:
        if isinstance(location.section, OpenArea):
            return
        self._locations[occupant] = AtSpot(spot=location.spot, section=OpenArea())
        self.add_event(
            OccupantLeftSectionEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, section=location.section
            )
        )

    def _stop_at(self, occupant: Occupant, spot: SpotId) -> None:
        self._locations[occupant] = AtSpot(spot=spot, section=OpenArea())

    def _announce_arrival(
        self, occupant: Occupant, spot: SpotId, origin: CameThrough | Teleported, now: WorldTick
    ) -> None:
        self.add_event(
            OccupantEnteredSpotEvent(
                **new_event_stamp(), world_id=self._world_id, occupant=occupant, spot=spot, origin=origin, at=now
            )
        )

    def _spot_of(self, occupant: Occupant) -> SpotId | None:
        location = self._locations.get(occupant)
        return location.spot if isinstance(location, AtSpot) else None


def _resumed(location: AtSpot | TravelPosition, nouns: DeclaredNouns) -> Location:
    if isinstance(location, AtSpot):
        nouns.require_declared_spot(location.spot)
        if not isinstance(location.section, OpenArea):
            section = nouns.section_of(location.section)
            if section.spot_id != location.spot:
                raise OccupantNotAtSectionSpotException(
                    f"{location.section.value} is in {section.spot_id.value!r}, not {location.spot.value!r}"
                )
        return location
    nouns.require_declared_spot(location.departed_from)
    return location.resumed_on(tuple(nouns.passage_of(passage) for passage in location.route_passages))
