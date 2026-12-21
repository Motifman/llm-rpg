from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.declaration.character import GroupDeclaration, GroupingDeclaration
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    ItemStateKeyDeclaration,
    ObjectDeclaration,
    ObjectStateKeyDeclaration,
    StateValue,
)
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration, WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.spot import (
    PassageDeclaration,
    SpotAtmosphere,
    SpotDeclaration,
    SpotSectionDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    DayNightDeclaration,
    NoDayNight,
    TimeOfDay,
    WeatherState,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people.person_handle import PersonHandle
from ai_rpg_world.game_world.domain.person import Busy, NotBusy, NotInAnyGroup, Outcome, StatusEffect, Undecided
from ai_rpg_world.game_world.domain.person.shown_body import BodyChange
from ai_rpg_world.game_world.domain.rules.fatigue_rule import FatigueRule
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    DescriptionText,
    DisplayName,
    FatigueAmount,
    Gold,
    GroupId,
    HitPoints,
    HungerAmount,
    InteractionId,
    ItemSpecId,
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    PassageId,
    PersonId,
    SpotId,
    SpotSectionId,
    StatusEffectType,
    Ticks,
    WorldStageId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import ReadinessToAct
from ai_rpg_world.game_world.domain.whereabouts import (
    Location,
    NotAtSpot,
    Occupant,
    OpenArea,
    PassageInState,
    PersonOccupant,
    TravelInProgress,
)

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.subject import Anyone
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
    from ai_rpg_world.game_world.domain.declaration.verb.discoverable_declaration import DiscoverableDeclaration
    from ai_rpg_world.game_world.domain.declaration.verb.happening_declaration import HappeningDeclaration
    from ai_rpg_world.game_world.domain.declaration.verb.reaction_declaration import ReactionDeclaration
    from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
    from ai_rpg_world.game_world.domain.monster.monster_state import MonsterState
    from ai_rpg_world.game_world.domain.perception.missed_notice import MissedNotice
    from ai_rpg_world.game_world.domain.perception.perceiver import Perceiver
    from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
    from ai_rpg_world.game_world.domain.world_progress.group_decision import Abstain, VoteFor
    from ai_rpg_world.game_world.domain.world_records import NeverDone, NeverFired


class WhereaboutsReading(Protocol):
    def has_placed(self, occupant: Occupant) -> bool: ...

    def location_of(self, occupant: Occupant) -> Location: ...

    def sections_of_occupants_at(self, spot: SpotDeclaration) -> Mapping[Occupant, SpotSectionId | OpenArea]: ...

    def spot_of(self, occupant: Occupant) -> SpotId | NotAtSpot: ...

    def spot_standing_on(self, occupant: Occupant) -> SpotId: ...

    def occupants_at(self, spot: SpotDeclaration) -> tuple[Occupant, ...]: ...

    def are_together(self, actor: Occupant, target: Occupant) -> bool: ...

    def is_at(self, occupant: Occupant, spot: SpotDeclaration) -> bool: ...

    def is_travelling(self, occupant: Occupant) -> bool: ...

    def travel_of(self, occupant: Occupant) -> TravelInProgress | None: ...

    def is_in_section(self, occupant: Occupant, section: SpotSectionDeclaration) -> bool: ...

    def can_reach(
        self, occupant: Occupant, obj: ObjectDeclaration, sections: tuple[SpotSectionDeclaration, ...]
    ) -> bool: ...


class PassageStatesReading(Protocol):
    def is_traversable(self, passage: PassageDeclaration) -> bool: ...

    def closed_passages(self) -> frozenset[PassageId]: ...

    def passages_from(
        self, spot: SpotDeclaration, declared: tuple[PassageDeclaration, ...]
    ) -> tuple[PassageId, ...]: ...

    def in_state(self, passage: PassageDeclaration) -> PassageInState: ...

    def touching(
        self, spot: SpotDeclaration, declared: tuple[PassageDeclaration, ...]
    ) -> tuple[PassageInState, ...]: ...

    def is_revealed(self, passage: PassageDeclaration) -> bool: ...

    def sound_carrying(self, declared: tuple[PassageDeclaration, ...]) -> tuple[PassageInState, ...]: ...


class SpotAtmospheresReading(Protocol):
    def atmosphere_of(self, spot: SpotDeclaration) -> SpotAtmosphere: ...


class PersonOutcomesReading(Protocol):
    def outcome_of(self, person: PersonId) -> Outcome | Undecided: ...

    def has_left_the_world(self, person: PersonId) -> bool: ...

    def people_in_world(self) -> tuple[PersonId, ...]: ...

    def all_decided(self) -> bool: ...

    def is_undecided(self, person: PersonId) -> bool: ...


class GroupMembershipReading(Protocol):
    def is_member(self, person: PersonId, group: GroupDeclaration) -> bool: ...

    def members_of(self, group: GroupDeclaration) -> frozenset[PersonId]: ...

    def group_of(self, person: PersonId, grouping: GroupingDeclaration) -> GroupId | NotInAnyGroup: ...


class WorldClockReading(Protocol):
    def now(self) -> WorldTick: ...

    def time_of_day(self, day_night: DayNightDeclaration | NoDayNight) -> TimeOfDay: ...


class WorldEndingReading(Protocol):
    def has_ended(self) -> bool: ...


class WeatherReading(Protocol):
    def current(self) -> WeatherState: ...


class WorldStageReading(Protocol):
    def current(self) -> WorldStageId: ...

    def entered_at(self) -> WorldTick: ...

    def declaration_in(self, nouns: DeclaredNouns) -> WorldStageDeclaration: ...

    def has_changes_awaiting_effect(self) -> bool: ...


class PersonVitalsReading(Protocol):
    def change_since_shown(self) -> BodyChange: ...

    def is_busy(self, now: WorldTick) -> bool: ...

    def doing_at(self, now: WorldTick) -> Busy | NotBusy: ...

    def hp(self) -> HitPoints: ...

    def hunger(self) -> HungerAmount: ...

    def fatigue(self) -> FatigueAmount: ...

    def felt_status_effects(self) -> tuple[StatusEffect, ...]: ...

    def has_status_effect(self, kind: StatusEffectType) -> bool: ...

    def looks_to_others(self, fatigue: FatigueRule) -> tuple[DisplayName, ...]: ...

    def can_act(self) -> bool: ...

    def acts_in_living_body(self, outcome_undecided: bool) -> bool: ...

    def readiness_to_act(self, now: WorldTick, outcome_undecided: bool, travelling: bool) -> ReadinessToAct: ...

    def is_dead(self) -> bool: ...

    def is_down(self) -> bool: ...

    def occupant_in_world(self, departed_persons_act: bool) -> PersonOccupant: ...

    def perceiver_at(self, location: Location, departed_persons_act: bool, attentive: bool) -> Perceiver: ...

    def perceiver_after_leaving(self) -> Perceiver: ...

    def fatigue_reached_limit(self, rule: FatigueRule) -> bool: ...


class PersonInventoryReading(Protocol):
    def items(self) -> tuple[ItemInstanceId, ...]: ...

    def held_items(self) -> tuple[ItemInstanceId, ...]: ...

    def packed_items(self) -> tuple[ItemInstanceId, ...]: ...

    def is_full(self) -> bool: ...

    def available_gold(self) -> Gold: ...

    def count_of(self, spec: ItemSpecId) -> Count: ...

    def items_to_give_up(self, spec: ItemSpecId, count: Count) -> tuple[ItemInstanceId, ...]: ...

    def random_packed_item(self, random: RandomSource) -> ItemInstanceId: ...


class ItemReading(Protocol):
    @property
    def spec_id(self) -> ItemSpecId: ...

    def value_of(self, key: ItemStateKeyDeclaration) -> StateValue: ...

    def age(self, now: WorldTick) -> Ticks: ...

    def left_to_last(self, now: WorldTick) -> DisplayName | None: ...

    def gives_light(self) -> bool: ...


class ObjectStateReading(Protocol):
    def value_of(self, key: ObjectStateKeyDeclaration, now: WorldTick) -> StateValue: ...

    def count_of(self, key: ObjectStateKeyDeclaration, now: WorldTick) -> Count: ...

    def stock_of(self, key: ObjectStateKeyDeclaration, now: WorldTick) -> Count: ...

    def is_revealed(self) -> bool: ...


class GroundItemsReading(Protocol):
    def items(self) -> tuple[ItemInstanceId, ...]: ...

    def contains(self, item: ItemInstanceId) -> bool: ...


class MonsterReading(Protocol):
    @property
    def monster_id(self) -> MonsterId: ...

    def number(self) -> MonsterNumber: ...

    def spec_id(self) -> MonsterSpecId: ...

    def called(self, nouns: DeclaredNouns) -> DisplayName: ...

    def description(self) -> DescriptionText: ...

    def health(self) -> HitPoints: ...

    def is_dead(self) -> bool: ...

    def state(self) -> MonsterState: ...


class MonsterSpawnRecordsReading(Protocol):
    def was_killed(self, spawn: MonsterSpawnId) -> bool: ...

    def spec_of(self, monster: MonsterId, nouns: DeclaredNouns) -> MonsterSpecId: ...

    def called(self, monster: MonsterId, nouns: DeclaredNouns) -> DisplayName: ...


class SpotSearchProgressReading(Protocol):
    def search_count(self, person: PersonId) -> Count: ...

    def is_found(self, discoverable: DiscoverableDeclaration, person: PersonId) -> bool: ...


class ScenarioProgressReading(Protocol):
    def may_fire(self, happening: HappeningDeclaration, now: WorldTick) -> bool: ...

    def reaction_changed(self, reaction: ReactionDeclaration, truth: bool) -> bool: ...

    def last_fired_at(self, happening: HappeningId) -> WorldTick | NeverFired: ...


class MissedNoticesReading(Protocol):
    def notices(self) -> tuple[MissedNotice, ...]: ...


class LatestActionsReading(Protocol):
    def last_done_at(self, who: PersonId | Anyone, action: ActionKind | InteractionId) -> WorldTick | NeverDone: ...


class WorldFlagsReading(Protocol):
    def is_raised(self, flag: FlagDeclaration) -> bool: ...


class GroupDecisionReading(Protocol):
    def is_open(self) -> bool: ...

    def involves(self, person: PersonId) -> bool: ...

    def has_result_awaiting_effect(self) -> bool: ...

    def ballot_choices_for(self, voter: PersonId, people: tuple[PersonId, ...]) -> tuple[VoteFor | Abstain, ...]: ...

    def ballot_refusal(self, voter: PersonId, choice: VoteFor | Abstain) -> WorldRefusal | None: ...


class NamesKnownReading(Protocol):
    def knows(self, person: PersonId) -> bool: ...


class PeopleRegisterReading(Protocol):
    def handle_of(self, person: PersonId) -> PersonHandle: ...

    def name_of(self, person: PersonId) -> DisplayName: ...

    def has_name(self, person: PersonId) -> bool: ...

    def appearance_of(self, person: PersonId) -> DescriptionText: ...
