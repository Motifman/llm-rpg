from __future__ import annotations

from collections.abc import Callable
from typing import Any, final

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import (
    MonsterAttackedPersonEvent,
    MonsterDamagedEvent,
    MonsterDiedEvent,
    MonsterLeftWorldEvent,
    MonsterSpawnedEvent,
    MonsterStateChangedEvent,
)
from ai_rpg_world.game_world.domain.objects_and_items.ground_items import (
    GroundItemPlacedEvent,
    GroundItemTakenEvent,
)
from ai_rpg_world.game_world.domain.objects_and_items.item import (
    ItemCameIntoWorldEvent,
    ItemLeftWorldEvent,
    ItemRanOutEvent,
    ItemStateChangedEvent,
)
from ai_rpg_world.game_world.domain.objects_and_items.object_state import (
    ObjectRevealedEvent,
    ObjectStateChangedEvent,
    TextWrittenEvent,
)
from ai_rpg_world.game_world.domain.objects_and_items.person_inventory import (
    GoldEarnedEvent,
    GoldPaidEvent,
    ItemGivenUpEvent,
    ItemHeldEvent,
    ItemPutAwayEvent,
    ItemReceivedEvent,
)
from ai_rpg_world.game_world.domain.objects_and_items.spot_search_progress import (
    DiscoverableFoundEvent,
    SpotSearchedEvent,
    SpotSearchFoundNothingEvent,
)
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.people.people_register import (
    PersonNamedEvent,
)
from ai_rpg_world.game_world.domain.perception import ItemRanOutNotice, Stimulus
from ai_rpg_world.game_world.domain.person.group_membership import (
    PersonJoinedGroupEvent,
    PersonLeftGroupEvent,
)
from ai_rpg_world.game_world.domain.person.person_outcomes import (
    PersonOutcomeDecidedEvent,
)
from ai_rpg_world.game_world.domain.person.person_vitals_events import (
    FatigueLevelChangedEvent,
    HungerLevelChangedEvent,
    PersonBecameBusyEvent,
    PersonBodyShownEvent,
    PersonDamagedEvent,
    PersonDiedEvent,
    PersonFellEvent,
    PersonHealedEvent,
    PersonRevivedEvent,
    StatusEffectAddedEvent,
    StatusEffectExpiredEvent,
)
from ai_rpg_world.game_world.domain.whereabouts.passage_state_events import (
    PassageRemovedEvent,
    PassageRevealedEvent,
    PassageStateChangedEvent,
)
from ai_rpg_world.game_world.domain.whereabouts.spot_atmosphere_events import (
    SpotAtmosphereChangedEvent,
)
from ai_rpg_world.game_world.domain.whereabouts.whereabouts_events import (
    OccupantEnteredSectionEvent,
    OccupantEnteredSpotEvent,
    OccupantLeftSectionEvent,
    OccupantLeftSpotEvent,
    OccupantPlacedEvent,
    OccupantRemovedEvent,
    OccupantTeleportedEvent,
    TravelBlockedEvent,
    TravelCancelledEvent,
    TravelStartedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.group_decision import (
    BallotCastEvent,
    ChoiceWithdrawnEvent,
    GroupDecisionReachedEvent,
    GroupDecisionResultTookEffectEvent,
    GroupDecisionStartedEvent,
    GroupDecisionUnresolvedEvent,
    VoterWithdrawnEvent,
)
from ai_rpg_world.game_world.domain.world_progress.weather import (
    WeatherChangedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.world_clock import (
    TimeOfDayChangedEvent,
    WorldTickAdvancedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.world_ending import (
    WorldEndedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.world_stage import (
    WorldStageChangedEvent,
    WorldStageChangesTookEffectEvent,
)
from ai_rpg_world.game_world.domain.world_records.joint_action_progress import (
    JointActionCompletedEvent,
    JointActionSettlement,
    JointActionTimedOutEvent,
)
from ai_rpg_world.game_world.domain.world_records.latest_actions import (
    ActionAttemptFailedEvent,
    PersonActedEvent,
)
from ai_rpg_world.game_world.domain.world_records.scenario_progress import (
    HappeningFiredEvent,
    ReactionFiredEvent,
)
from ai_rpg_world.game_world.domain.world_records.world_flags import (
    WorldFlagLoweredEvent,
    WorldFlagRaisedEvent,
)


class UntranslatedEventKindError(LookupError):
    pass


def _arrival(event: OccupantEnteredSpotEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.arrival_stimuli(event.spot, event.occupant, event.origin, event.at, facts)


def _departure(event: TravelStartedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.departure_stimuli(event.occupant, event.route, facts.now(), facts)


def _acted(event: PersonActedEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    situation = ActorSituation(at_spot=event.at_spot, actor_as=event.actor_as, item_specs=event.item_specs)
    return event.attempt.witnessed_in(design, situation).stimuli_at(
        event.at_spot, event.actor_as, event.present, event.at
    )


def _failed(event: ActionAttemptFailedEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return event.refusal.stimuli_at(design, event.item_specs, event.at_spot, event.actor_as, event.at)


def _happened(event: HappeningFiredEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return design.happening(event.happening_id).stimuli_when_fired(
        event.refusal, event.audience, event.present, event.at
    )


def _joint_completed(event: JointActionCompletedEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return design.joint_action(event.joint_id).stimuli_when_settled(
        JointActionSettlement.COMPLETED, event.refusal, event.audience, event.present, event.at
    )


def _joint_timed_out(event: JointActionTimedOutEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return design.joint_action(event.joint_id).stimuli_when_settled(
        JointActionSettlement.TIMED_OUT, event.refusal, event.audience, event.present, event.at
    )


def _outcome_decided(event: PersonOutcomeDecidedEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return event.outcome.announced_to(event.person, event.at)


def _time_of_day_changed(event: TimeOfDayChangedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.day_night.phase_named(event.after).stimuli_when_entered(facts, event.at)


def _group_decision_started(
    event: GroupDecisionStartedEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.group_decision_started_stimuli(event, facts)


def _ballot_cast(event: BallotCastEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.ballot_cast_stimuli(event, facts)


def _choice_withdrawn(event: ChoiceWithdrawnEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.choice_withdrawn_stimuli(event, facts)


def _group_decision_reached(
    event: GroupDecisionReachedEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.group_decision_reached_stimuli(event, facts)


def _group_decision_unresolved(
    event: GroupDecisionUnresolvedEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.group_decision_unresolved_stimuli(event, facts)


def _monster_spawned(event: MonsterSpawnedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.monster_spawned_stimuli(event, facts)


def _monster_left_world(event: MonsterLeftWorldEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.monster_left_world_stimuli(event, facts)


def _monster_died(event: MonsterDiedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.monster_died_stimuli(event, facts)


def _person_fell(event: PersonFellEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.person_fell_stimuli(event, facts)


def _person_died(event: PersonDiedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.person_died_stimuli(event, facts)


def _status_effect_began(event: StatusEffectAddedEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
    return design.status_effect_began_stimuli(event, facts)


def _status_effect_ended(
    event: StatusEffectExpiredEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.status_effect_ended_stimuli(event, facts)


def _monster_attacked(
    event: MonsterAttackedPersonEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.monster_attacked_stimuli(event, facts)


def _monster_state_changed(
    event: MonsterStateChangedEvent, design: WorldDesign, facts: WorldFacts
) -> tuple[Stimulus, ...]:
    return design.monster_state_changed_stimuli(event, facts)


def _ran_out(event: ItemRanOutEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    text = design.nouns.item_spec_of(event.spec_id).lasts.ended_notice()
    return (event.where.read(ItemRanOutNotice(text, event.at)),)


def _received(event: ItemReceivedEvent, design: WorldDesign) -> tuple[Stimulus, ...]:
    return (design.belongings_texts.received_by(event.person, design.nouns.item_spec_of(event.spec).name, event.at),)


_TRANSLATIONS: dict[type[DomainEvent], Callable[[Any, WorldDesign], tuple[Stimulus, ...]]] = {
    ItemReceivedEvent: _received,
    ItemRanOutEvent: _ran_out,
    PersonActedEvent: _acted,
    ActionAttemptFailedEvent: _failed,
    HappeningFiredEvent: _happened,
    JointActionCompletedEvent: _joint_completed,
    JointActionTimedOutEvent: _joint_timed_out,
    PersonOutcomeDecidedEvent: _outcome_decided,
}

_TRANSLATIONS_READING_THE_WORLD: dict[
    type[DomainEvent], Callable[[Any, WorldDesign, WorldFacts], tuple[Stimulus, ...]]
] = {
    TimeOfDayChangedEvent: _time_of_day_changed,
    MonsterSpawnedEvent: _monster_spawned,
    MonsterLeftWorldEvent: _monster_left_world,
    MonsterDiedEvent: _monster_died,
    PersonFellEvent: _person_fell,
    PersonDiedEvent: _person_died,
    StatusEffectAddedEvent: _status_effect_began,
    StatusEffectExpiredEvent: _status_effect_ended,
    MonsterAttackedPersonEvent: _monster_attacked,
    MonsterStateChangedEvent: _monster_state_changed,
    OccupantEnteredSpotEvent: _arrival,
    TravelStartedEvent: _departure,
    GroupDecisionStartedEvent: _group_decision_started,
    BallotCastEvent: _ballot_cast,
    ChoiceWithdrawnEvent: _choice_withdrawn,
    GroupDecisionReachedEvent: _group_decision_reached,
    GroupDecisionUnresolvedEvent: _group_decision_unresolved,
}

NOT_PERCEIVED_EVENT_KINDS: frozenset[type[DomainEvent]] = frozenset(
    {
        DiscoverableFoundEvent,
        FatigueLevelChangedEvent,
        PersonBodyShownEvent,
        GoldEarnedEvent,
        GoldPaidEvent,
        GroundItemPlacedEvent,
        GroundItemTakenEvent,
        GroupDecisionResultTookEffectEvent,
        HungerLevelChangedEvent,
        ItemCameIntoWorldEvent,
        ItemGivenUpEvent,
        ItemHeldEvent,
        ItemLeftWorldEvent,
        ItemPutAwayEvent,
        ItemStateChangedEvent,
        MonsterDamagedEvent,
        ObjectRevealedEvent,
        ObjectStateChangedEvent,
        OccupantEnteredSectionEvent,
        OccupantLeftSectionEvent,
        OccupantLeftSpotEvent,
        OccupantPlacedEvent,
        OccupantRemovedEvent,
        OccupantTeleportedEvent,
        PassageRemovedEvent,
        PassageRevealedEvent,
        PassageStateChangedEvent,
        PersonBecameBusyEvent,
        PersonDamagedEvent,
        PersonHealedEvent,
        PersonJoinedGroupEvent,
        PersonLeftGroupEvent,
        PersonLearnedNameEvent,
        PersonNamedEvent,
        PersonRevivedEvent,
        ReactionFiredEvent,
        SpotAtmosphereChangedEvent,
        SpotSearchedEvent,
        SpotSearchFoundNothingEvent,
        TextWrittenEvent,
        TravelBlockedEvent,
        TravelCancelledEvent,
        VoterWithdrawnEvent,
        WeatherChangedEvent,
        WorldEndedEvent,
        WorldFlagLoweredEvent,
        WorldFlagRaisedEvent,
        WorldStageChangedEvent,
        WorldStageChangesTookEffectEvent,
        WorldTickAdvancedEvent,
    }
)


@final
class StimulusTranslator:
    @classmethod
    def translated_kinds(cls) -> frozenset[type[DomainEvent]]:
        return frozenset((*_TRANSLATIONS, *_TRANSLATIONS_READING_THE_WORLD))

    def stimuli_of(self, event: DomainEvent, design: WorldDesign, facts: WorldFacts) -> tuple[Stimulus, ...]:
        kind = type(event)
        if kind in NOT_PERCEIVED_EVENT_KINDS:
            return ()
        if kind in _TRANSLATIONS_READING_THE_WORLD:
            return _TRANSLATIONS_READING_THE_WORLD[kind](event, design, facts)
        if kind not in _TRANSLATIONS:
            raise UntranslatedEventKindError(
                f"{kind.__name__} is neither translated into stimuli nor listed as not perceived"
            )
        return _TRANSLATIONS[kind](event, design)
