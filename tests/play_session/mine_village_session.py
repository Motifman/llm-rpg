from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import cast

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ChooseAction
from ai_rpg_world.being.application.current_working_memory import CurrentWorkingMemory
from ai_rpg_world.being.application.end_being_turn import EndBeingTurn
from ai_rpg_world.being.application.enter_environment import EnterEnvironment
from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory
from ai_rpg_world.being.application.learn_name_of_acquaintance import LearnNameOfAcquaintance
from ai_rpg_world.being.application.leave_environment import LeaveEnvironment
from ai_rpg_world.being.application.memo_argument import MEMO_FIELD_NAME
from ai_rpg_world.being.application.perceive_observation import PerceiveObservation
from ai_rpg_world.being.application.prepare_being import PrepareBeing
from ai_rpg_world.being.application.receive_action_taken import ReceiveActionTaken
from ai_rpg_world.being.application.write_episodes_on_leaving import WriteEpisodesOnLeaving
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.contract import OfferedBeingTools
from ai_rpg_world.being.domain.working_memory import Closing
from ai_rpg_world.being.infrastructure.in_memory_acquaintance_repository import InMemoryAcquaintanceRepository
from ai_rpg_world.being.infrastructure.in_memory_being_repository import InMemoryBeingRepository
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_memo_book_repository import InMemoryMemoBookRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from ai_rpg_world.being.infrastructure.in_memory_visited_places_repository import InMemoryVisitedPlacesRepository
from ai_rpg_world.being.infrastructure.memory_writing_on_threads import MemoryWritingOnThreads
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DeliveryChannel, DeliveryGuarantee, DomainEvent, EventDispatcher
from ai_rpg_world.game_world.application.accept_world_time_passage import AcceptWorldTimePassage
from ai_rpg_world.game_world.application.brief_entering_person import BriefEnteringPerson
from ai_rpg_world.game_world.application.check_readiness_to_act import CheckReadinessToAct
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.describe_action_taken import DescribeActionTaken
from ai_rpg_world.game_world.application.describe_scene import DescribeScene
from ai_rpg_world.game_world.application.mark_body_as_shown import MarkBodyAsShown
from ai_rpg_world.game_world.application.name_person import NamePerson
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.person.handlers.tell_name_learned_handler import TellNameLearnedHandler
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction
from ai_rpg_world.game_world.application.tell_current_time import TellCurrentTime
from ai_rpg_world.game_world.application.world_has_ended import WorldHasEnded
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.perception import (
    Notable,
    NoTarget,
    NotNoticedLater,
    NotSeenWithoutActor,
    SightStimulus,
    SightTexts,
)
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore, connect_world_file
from ai_rpg_world.play_session.application.beings_taking_turns import (
    BeingsTakingTurnsAtOnce,
    BeingsTakingTurnsOneByOne,
    BeingTurnSteps,
    ChoiceResultsReceiver,
)
from ai_rpg_world.play_session.application.end_play_session import EndPlaySession, EndPlaySessionCommand
from ai_rpg_world.play_session.application.hand_learned_name_to_being import HandLearnedNameToBeing
from ai_rpg_world.play_session.application.hand_observation_to_being import HandObservationToBeing
from ai_rpg_world.play_session.application.handlers.pass_observation_to_being_handler import (
    PassObservationToBeingHandler,
)
from ai_rpg_world.play_session.application.play_rounds import PlayRounds, TurnTakers
from ai_rpg_world.play_session.application.play_state_store import PlayScope
from ai_rpg_world.play_session.application.start_play_session import StartPlaySession, StartPlaySessionCommand
from ai_rpg_world.play_session.domain.cast import BeingCastInWorldEvent, Cast
from ai_rpg_world.play_session.domain.turn_rounds import (
    ObservationPassedOnEvent,
    RoundClosedEvent,
    RoundCount,
    RoundOpenedEvent,
    TurnFinishedEvent,
    TurnRounds,
    TurnRoundsEvent,
)
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import SqlitePlayStateStore
from ai_rpg_world.play_session.infrastructure.roles_from_scenario import casting_by_person_name, roles_from_scenario
from tests.event_handoff_helpers import discard_events
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.support.being_scope import in_memory_being_scope

_MINE_VILLAGE = Path(__file__).parents[2] / "data" / "scenarios" / "mine_village_v2.yaml"
WORLD = WorldId("mine_village_v2#1")
ENVIRONMENT_NAME = "廃坑の山村"


@cache
def _scenario() -> LoadedScenario:
    return load_scenario(_MINE_VILLAGE)


def mine_village_design() -> WorldDesign:
    return _scenario().design


class _OpenWorldNoticed:
    def __init__(self, open_world: OpenWorld, on_opening: Callable[[], None]) -> None:
        self._open_world = open_world
        self._on_opening = on_opening

    def __call__(self, command: OpenWorldCommand) -> None:
        self._on_opening()
        self._open_world(command)


class MineVillageSession:
    """廃坑の山村 v2 を開き、4 人の Being を用意して入れたところ。"""

    def __init__(
        self,
        *,
        without: tuple[str, ...] = (),
        without_objective: tuple[str, ...] = (),
        round_limit: int = 100,
        wake_waiting_after: int = 3,
        on_opening_world: Callable[[], None] = lambda: None,
        delivers_world_events: bool = False,
    ) -> None:
        scenario = _scenario()
        self.world_file = connect_world_file(":memory:")
        self.store = SqliteWorldStore.create_on(
            self.world_file,
            world_id=WORLD,
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=scenario.design,
            random=SeedableRandomSource(0),
        )
        self.beings = InMemoryBeingRepository()
        self.acquaintances = InMemoryAcquaintanceRepository(handoff=discard_events)
        self.clock = InMemoryMemoryTurnClock()
        self.memory_writing = MemoryWritingOnThreads(wait_limit_seconds=2.0)
        self.short_term_memories = InMemoryShortTermMemoryRepository(handoff=self.memory_writing.handoff)
        self.episodes = InMemoryEpisodeRepository(handoff=discard_events)
        self.memo_books = InMemoryMemoBookRepository(handoff=discard_events)
        self.visited_places = InMemoryVisitedPlacesRepository()
        self.being_scope = in_memory_being_scope(
            beings=self.beings,
            short_term_memories=self.short_term_memories,
            episodes=self.episodes,
            memo_books=self.memo_books,
            acquaintances=self.acquaintances,
            visited_places=self.visited_places,
            memory_turns=self.clock,
        )
        self.cast_events: list[BeingCastInWorldEvent] = []
        self.turn_round_events: list[TurnRoundsEvent] = []
        self.play_scope = PlayScope(SqlitePlayStateStore.create(self.world_file), self._hand_off_play_state_events)
        self.casts = _CastsThroughScope(self.play_scope)
        self.turn_rounds = _TurnRoundsThroughScope(self.play_scope)
        distributor = CommittedEventsDistributor()
        self.scope = scope = CommandScope(self.store, distributor)
        self.start = StartPlaySession(
            open_world=cast(OpenWorld, _OpenWorldNoticed(OpenWorld(self.store), on_opening_world)),
            name_person=NamePerson(scope),
            brief=BriefEnteringPerson(scenario.design),
            prepare_being=PrepareBeing(self.being_scope),
            enter_environment=EnterEnvironment(self.being_scope),
            scope=self.play_scope,
        )
        self.command = StartPlaySessionCommand(
            open_world=OpenWorldCommand(world_id=WORLD, design=scenario.design),
            environment_name=ENVIRONMENT_NAME,
            roles=tuple(
                replace(role, objective=None) if role.person.value in without_objective else role
                for role in roles_from_scenario(scenario)
                if role.person.value not in without
            ),
            casting=casting_by_person_name(scenario),
            round_limit=RoundCount(round_limit),
            wake_waiting_after=RoundCount(wake_waiting_after),
        )

        day_night = scenario.design.day_night.declared()
        self._turn_round_dispatcher: EventDispatcher[None] = EventDispatcher(failure_observer=_ignore_failure)
        self._turn_round_dispatcher.register_after_commit(
            ObservationPassedOnEvent,
            PassObservationToBeingHandler(self.play_scope, PerceiveObservation(self.being_scope)).handle,
            channel=DeliveryChannel.OBSERVATION,
            guarantee=DeliveryGuarantee.DURABLE_RETRY,
        )
        receiver = HandObservationToBeing(WORLD, self.play_scope)
        self.deliver_perception = DeliverPerception(
            scope,
            ObservationExit(WORLD, day_night, scenario.design.clock_wording, receiver),
            PerceptionReportsReceived(),
        )
        self.hand_learned_name = HandLearnedNameToBeing(
            WORLD, self.play_scope, LearnNameOfAcquaintance(self.being_scope)
        )
        if delivers_world_events:
            distributor.register_receiver(
                DeliverPerceptionOfCommittedEvents(scope, scenario.design, self.deliver_perception)
            )
            distributor.register_handler(PersonLearnedNameEvent, TellNameLearnedHandler(self.hand_learned_name))
        self.episode_writer = ScriptedEpisodeWriter()
        self.memory_writing.write_with(
            backstory_writer=ScriptedBackstoryWriter(),
            episode_writer=self.episode_writer,
            scope=self.being_scope,
        )
        self.end_play = EndPlaySession(
            scope=self.play_scope,
            leave_environment=LeaveEnvironment(
                scope=self.being_scope,
                writing_in_background=self.memory_writing,
                write_episodes=WriteEpisodesOnLeaving(self.being_scope, self.episode_writer),
            ),
        )

    def beings_taking_turns(self, completion: ActionChoosingCompletion) -> BeingsTakingTurnsOneByOne:
        return BeingsTakingTurnsOneByOne(self.turn_steps(completion))

    def beings_taking_turns_at_once(self, completion: ActionChoosingCompletion) -> BeingsTakingTurnsAtOnce:
        return BeingsTakingTurnsAtOnce(self.turn_steps(completion))

    def turn_steps(self, completion: ActionChoosingCompletion) -> BeingTurnSteps:
        design = _scenario().design
        day_night = design.day_night.declared()
        settle = SettleWorldConditions(self.scope, design)
        return BeingTurnSteps(
            world=WORLD,
            scope=self.play_scope,
            being_tools=OfferedBeingTools(
                inner_thought="inner_thought",
                memo=MEMO_FIELD_NAME,
                episode_recall="episode_recall",
                episode_index_revision="episode_revise_index",
                episode_index_shown=True,
            ),
            closing=Closing(instruction=design.working_memory_texts.closing),
            recent_events_preamble=design.working_memory_texts.recent_events_preamble,
            describe_scene=DescribeScene(self.scope, design),
            mark_body_as_shown=MarkBodyAsShown(self.scope),
            offer_choices=OfferActionChoices(self.scope, design),
            tell_time=TellCurrentTime(self.scope, day_night, _scenario().design.clock_wording),
            choose_action=ChooseAction(
                scope=self.being_scope,
                completion=completion,
                episode_index_limit=5,
                recall_limit=3,
                writing_in_background=self.memory_writing,
            ),
            take_chosen_action=TakeChosenAction(self.scope, design, settle),
            describe_taken=DescribeActionTaken(WORLD, self.scope, design, day_night),
            receive_taken=ReceiveActionTaken(self.being_scope),
            end_being_turn=EndBeingTurn(self.being_scope),
            choice_results=_ChoiceResultsIgnored(),
        )

    def play_rounds(self, turn_takers: TurnTakers, *, world_has_ended: WorldHasEnded | None = None) -> PlayRounds:
        design = _scenario().design
        return PlayRounds(
            scope=self.play_scope,
            turn_takers=turn_takers,
            check_readiness=CheckReadinessToAct(self.scope),
            world_has_ended=world_has_ended or WorldHasEnded(self.scope),
            accept_time_passage=AcceptWorldTimePassage(self.scope, design),
        )

    def _hand_off_play_state_events(self, events: Sequence[DomainEvent]) -> None:
        self.cast_events.extend(e for e in events if isinstance(e, BeingCastInWorldEvent))
        self.turn_round_events.extend(e for e in events if isinstance(e, TURN_ROUNDS_EVENT_TYPES))
        self._turn_round_dispatcher.handoff(events)

    def ended(self) -> None:
        """Being を世界から離し、裏の書き起こしを止める。"""
        try:
            self.end_play(EndPlaySessionCommand(WORLD))
        finally:
            self.memory_writing.shutdown()

    def started(self) -> MineVillageSession:
        self.start(self.command)
        return self


class _ChoiceResultsIgnored(ChoiceResultsReceiver):
    def handed_to_world(self, *_: object) -> None:
        pass

    def kept_from_world(self, *_: object) -> None:
        pass

    def choosing_failed(self, *_: object) -> None:
        pass


def _ignore_failure(*_: object) -> None:
    pass


TURN_ROUNDS_EVENT_TYPES = (RoundOpenedEvent, TurnFinishedEvent, RoundClosedEvent, ObservationPassedOnEvent)


class _CastsThroughScope:
    """テストが配役を読み書きするための口。1 回ごとに遊びの進行の範囲を開いて確定する。"""

    def __init__(self, scope: PlayScope) -> None:
        self._scope = scope

    def get(self, world: WorldId) -> Cast:
        return self._scope.run(lambda session: session.casts().get(world))

    def save(self, cast: Cast) -> None:
        self._scope.run(lambda session: session.casts().save(cast))


class _TurnRoundsThroughScope:
    """テストが巡りを読み書きするための口。1 回ごとに遊びの進行の範囲を開いて確定する。"""

    def __init__(self, scope: PlayScope) -> None:
        self._scope = scope

    def get(self, world: WorldId) -> TurnRounds:
        return self._scope.run(lambda session: session.turn_rounds().get(world))

    def save(self, rounds: TurnRounds) -> None:
        self._scope.run(lambda session: session.turn_rounds().save(rounds))


def door_breaks_at(spot: SpotId, *, by: PersonId | None = None) -> SightStimulus:
    actor = {} if by is None else {"actor": by}
    clear = "扉が壊れた" if by is None else "{actor}が扉を壊した"
    return SightStimulus(
        where=spot,
        witness=SightTexts(
            clear=TextWithUnassignedPeople(clear).about(actor),
            dim=TextWithUnassignedPeople("何かが崩れた").about({}),
            unseen_actor=NotSeenWithoutActor(),
            noticed_later=NotNoticedLater(),
        ),
        target=NoTarget(),
        seen_in_dark=False,
        actor_departed=False,
        involved=() if by is None else (by,),
        salience=Notable(),
        kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        at=WorldTick(0),
        present=WhoeverIsThere(),
    )
