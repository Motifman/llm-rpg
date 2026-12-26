from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import final

from typing_extensions import assert_never

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ChooseAction
from ai_rpg_world.being.application.current_working_memory import CurrentWorkingMemory
from ai_rpg_world.being.application.end_being_turn import EndBeingTurn
from ai_rpg_world.being.application.enter_environment import EnterEnvironment
from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory
from ai_rpg_world.being.application.learn_name_of_acquaintance import LearnNameOfAcquaintance
from ai_rpg_world.being.application.leave_environment import LeaveEnvironment
from ai_rpg_world.being.application.memo_argument import MEMO_FIELD_NAME
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingDefect
from ai_rpg_world.being.application.perceive_observation import PerceiveObservation
from ai_rpg_world.being.application.prepare_being import PrepareBeing
from ai_rpg_world.being.application.receive_action_taken import ReceiveActionTaken
from ai_rpg_world.being.application.write_episodes_on_leaving import WriteEpisodesOnLeaving
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.contract import OfferedBeingTools
from ai_rpg_world.being.domain.backstory_writer import BackstoryWriter
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import EpisodeWriter
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.working_memory import Closing
from ai_rpg_world.being.infrastructure.memory_writing_on_threads import MemoryWritingOnThreads
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
from ai_rpg_world.eventing import DeliveryChannel, DeliveryGuarantee, DomainEvent, EventDispatcher, EventHandler
from ai_rpg_world.experiment.infrastructure.choice_results import ChoiceResultsWritten
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import (
    STOP_AT_ROUND_LIMIT_BY_INTERRUPTING,
    GameWorldPlaySettings,
)
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall
from ai_rpg_world.experiment.infrastructure.llm_call_capture import (
    CapturedActionChoosing,
    CountedPromptSink,
    LabeledBackstoryWriter,
    LabeledChooseAction,
    LabeledEpisodeWriter,
    LlmCallCapture,
    LlmCallLabel,
)
from ai_rpg_world.experiment.infrastructure.observations_written import ObservationsWritten
from ai_rpg_world.experiment.infrastructure.outcomes_in_order_decided import (
    OutcomeDecidedInOccurrence,
    OutcomesInOrderDecided,
)
from ai_rpg_world.experiment.infrastructure.ranges_forgotten_without_backstory import (
    RangeForgottenWithoutBackstory,
    RangesForgottenWithoutBackstory,
)
from ai_rpg_world.game_world.application.accept_world_time_passage import AcceptWorldTimePassage
from ai_rpg_world.game_world.application.brief_entering_person import BriefEnteringPerson
from ai_rpg_world.game_world.application.check_readiness_to_act import CheckReadinessToAct
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import (
    CommittedEventsDistributor,
    CommittedEventsReceiver,
)
from ai_rpg_world.game_world.application.deliver_notices_on_leaving import DeliverNoticesOnLeaving
from ai_rpg_world.game_world.application.deliver_notices_on_waking import DeliverNoticesOnWaking
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.deliver_surroundings import DeliverSurroundings
from ai_rpg_world.game_world.application.describe_action_taken import DescribeActionTaken
from ai_rpg_world.game_world.application.describe_scene import DescribeScene
from ai_rpg_world.game_world.application.look_around import LookAround
from ai_rpg_world.game_world.application.mark_body_as_shown import MarkBodyAsShown
from ai_rpg_world.game_world.application.monster.drop_monster_loot import DropMonsterLoot
from ai_rpg_world.game_world.application.monster.handlers.drop_monster_loot_handler import DropMonsterLootHandler
from ai_rpg_world.game_world.application.monster.handlers.note_monster_kill_handler import NoteMonsterKillHandler
from ai_rpg_world.game_world.application.monster.note_monster_kill import NoteMonsterKill
from ai_rpg_world.game_world.application.name_person import NamePerson
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.perception.handlers.deliver_notices_on_leaving_handler import (
    DeliverNoticesOnLeavingHandler,
)
from ai_rpg_world.game_world.application.perception.handlers.deliver_notices_on_waking_handler import (
    DeliverNoticesOnWakingHandler,
)
from ai_rpg_world.game_world.application.perception.handlers.deliver_surroundings_on_arrival_handler import (
    DeliverSurroundingsOnArrivalHandler,
)
from ai_rpg_world.game_world.application.person.handlers.tell_name_learned_handler import TellNameLearnedHandler
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction
from ai_rpg_world.game_world.application.tell_current_time import TellCurrentTime
from ai_rpg_world.game_world.application.world_has_ended import WorldHasEnded, WorldHasEndedCommand
from ai_rpg_world.game_world.application.world_progress.handlers.withdraw_from_group_decision_handler import (
    WithdrawFromGroupDecisionHandler,
)
from ai_rpg_world.game_world.application.world_progress.withdraw_from_group_decisions import (
    WithdrawFromGroupDecisions,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import MonsterDiedEvent
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.person import (
    PersonFellEvent,
    PersonOutcomeDecidedEvent,
    PersonRevivedEvent,
)
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import OccupantEnteredSpotEvent
from ai_rpg_world.game_world.domain.world_records import ActionAttemptFailedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore, connect_world_file
from ai_rpg_world.play_session.application.beings_taking_turns import (
    BeingsTakingTurnsAtOnce,
    BeingsTakingTurnsOneByOne,
    BeingTurnSteps,
)
from ai_rpg_world.play_session.application.end_play_session import (
    EndPlaySession,
    EndPlaySessionCommand,
    PersonLeftEnvironment,
)
from ai_rpg_world.play_session.application.hand_learned_name_to_being import HandLearnedNameToBeing
from ai_rpg_world.play_session.application.hand_observation_to_being import HandObservationToBeing
from ai_rpg_world.play_session.application.handlers.pass_observation_to_being_handler import (
    PassObservationToBeingHandler,
)
from ai_rpg_world.play_session.application.play_rounds import (
    ChoosingRefusedForPayment,
    PlayRounds,
    PlayRoundsCommand,
    PlayStopped,
    WorldEnded,
)
from ai_rpg_world.play_session.application.play_state_store import PlayScope, PlayStateSession
from ai_rpg_world.play_session.application.resume_play_session import ResumePlaySession, ResumePlaySessionCommand
from ai_rpg_world.play_session.application.start_play_session import StartPlaySession, StartPlaySessionCommand
from ai_rpg_world.play_session.domain.cast import CastMember
from ai_rpg_world.play_session.domain.play_session_exception import CastNotFoundException, TurnRoundsNotFoundException
from ai_rpg_world.play_session.domain.turn_rounds import (
    ChoiceFailed,
    ChoosingKeptFailing,
    ObservationPassedOnEvent,
    RoundClosedEvent,
    RoundCount,
    RoundLimitReached,
    RoundOpenedEvent,
    RoundsStoppedAs,
    TurnFinishedEvent,
    TurnRoundsMemento,
)
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import SqlitePlayStateStore
from ai_rpg_world.play_session.infrastructure.roles_from_scenario import casting_by_person_name, roles_from_scenario

_logger = logging.getLogger(__name__)

_INNER_THOUGHT = "inner_thought"
_FAILED_CHOICES_KEPT = 20
_EPISODE_RECALL = "episode_recall"
_EPISODE_INDEX_REVISION = "episode_revise_index"


@final
@dataclass(frozen=True)
class GameWorldWriters:
    action_choosing: ActionChoosingCompletion
    episode_writer: EpisodeWriter
    backstory_writer: BackstoryWriter
    aux_calls: AuxCallsForwarded | None = None


@final
class AuxCallsForwarded:
    """LLM のクライアントは組み立てのときに補助の呼び出しの受け口を受け取るので、書く先は遊びを始めるときに渡す。"""

    def __init__(self) -> None:
        self._forward: Callable[[AuxLlmCall], None] = lambda call: None
        self._lock = threading.Lock()
        self.recorded = 0
        self.failed = 0

    def forward_to(self, forward: Callable[[AuxLlmCall], None]) -> None:
        self._forward = forward

    def record(self, call: AuxLlmCall) -> None:
        try:
            self._forward(call)
        except Exception:
            with self._lock:
                self.failed += 1
            _logger.warning("failed to write the cost of a game world aux LLM call", exc_info=True)
            return
        with self._lock:
            self.recorded += 1


@final
@dataclass(frozen=True)
class GameWorldPlayResult:
    stopped: PlayStopped
    last_tick: WorldTick
    finished_turns: int
    failed_choices: tuple[str, ...]
    writing_failures: dict[str, int]
    llm_calls_recorded: int = 0
    choices_resent_without_thinking: int = 0
    resent_choices_still_without_a_move: int = 0
    llm_calls_not_recorded: int = 0
    choice_results_recorded: int = 0
    choice_results_not_recorded: int = 0
    observations_recorded: int = 0
    observations_not_recorded: int = 0
    aux_llm_calls_recorded: int = 0
    aux_llm_calls_not_recorded: int = 0
    forgotten_without_backstory: tuple[tuple[PersonId, RangeForgottenWithoutBackstory], ...] = ()
    outcomes_decided: tuple[OutcomeDecidedInOccurrence, ...] = ()
    left_environment: tuple[PersonLeftEnvironment, ...] = ()
    late_ranges_dropped: dict[PersonId, int] = field(default_factory=dict)
    stopped_as: RoundsStoppedAs = RoundsStoppedAs.ENDED
    closed_rounds_at_start: int | None = None
    refused_handlers: Mapping[tuple[str, str], int] = field(default_factory=dict)
    refused_actions: Mapping[tuple[str, str], int] = field(default_factory=dict)
    misfit_choices: Mapping[str, int] = field(default_factory=dict)


class _RefusedActionsCounted(EventHandler[ActionAttemptFailedEvent]):
    def __init__(self) -> None:
        self.counts: Counter[tuple[str, str]] = Counter()

    def handle(self, event: ActionAttemptFailedEvent) -> None:
        self.counts[(event.refusal.attempt.kind().value, event.refusal.reason_code())] += 1


class _MisfitChoicesCounted:
    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()

    def receive(self, tool_name: str) -> None:
        self.counts[tool_name] += 1


class ResumeRefusedError(ValueError):
    pass


def _kept_random_state(store: SqliteWorldStore) -> str:
    state = store.random_state()
    if state is None:
        raise ResumeRefusedError("world.sqlite keeps no random state; it was not stopped, so it is not resumed")
    return state


def _failed_handing_off(*_: object) -> None:
    # 再送必須で登録したハンドラの失敗は handoff が投げ直すので、ここでは何もしない
    pass


def _register_perception_handlers(
    distributor: CommittedEventsDistributor,
    scope: CommandScope,
    design: WorldDesign,
    deliver_perception: DeliverPerception,
    observation_exit: ObservationExit,
) -> None:
    deliver_surroundings = DeliverSurroundings(LookAround(scope, design), design, observation_exit)
    distributor.register_handler(OccupantEnteredSpotEvent, DeliverSurroundingsOnArrivalHandler(deliver_surroundings))
    distributor.register_handler(
        PersonRevivedEvent,
        DeliverNoticesOnWakingHandler(
            DeliverNoticesOnWaking(scope, design, deliver_perception, deliver_surroundings, observation_exit)
        ),
    )
    distributor.register_handler(
        PersonOutcomeDecidedEvent, DeliverNoticesOnLeavingHandler(DeliverNoticesOnLeaving(scope, observation_exit))
    )


def _register_world_reactions(
    distributor: CommittedEventsDistributor, scope: CommandScope, design: WorldDesign
) -> None:
    distributor.register_handler(MonsterDiedEvent, NoteMonsterKillHandler(NoteMonsterKill(scope)))
    distributor.register_handler(MonsterDiedEvent, DropMonsterLootHandler(DropMonsterLoot(scope, design)))
    distributor.register_handler(
        PersonFellEvent, WithdrawFromGroupDecisionHandler(WithdrawFromGroupDecisions(scope, design))
    )


@final
class GameWorldPlay:
    def __init__(
        self,
        *,
        scenario_path: Path,
        scenario: LoadedScenario,
        scenario_hash: str,
        settings: GameWorldPlaySettings,
        writers: GameWorldWriters,
        round_limit: int,
        capture: LlmCallCapture | None = None,
        turns_at_once: bool = True,
        world_path: Path | None = None,
        beings_path: Path | None = None,
        resuming: bool = False,
    ) -> None:
        design = scenario.design
        self._writers = writers
        self._capture = capture or LlmCallCapture()
        self._choosing = CapturedActionChoosing(writers.action_choosing, self._capture)
        # 書き起こしは裏のスレッドで LLM を呼び、世界の保存先に触れないので、本線で覚えた tick と人を使う
        self._last_tick: int | None = None
        self._people_by_name: dict[str, tuple[PersonId, BeingId, int]] = {}
        day_night = design.day_night
        self.world = world = WorldId(f"{scenario_path.stem}#1")
        for stored_at in (world_path, beings_path):
            if stored_at is not None:
                stored_at.parent.mkdir(parents=True, exist_ok=True)
        # 巡りと世界を同じトランザクションで確定できるよう、world.sqlite への接続を 1 本にして両方の保存先に渡す
        self._random = SeedableRandomSource(settings.random_seed)
        self._interrupts_at_round_limit = settings.stop_at_round_limit == STOP_AT_ROUND_LIMIT_BY_INTERRUPTING
        self._world_file = connect_world_file(":memory:" if world_path is None else world_path)
        try:
            if resuming:
                self._store = SqliteWorldStore.open_on(
                    self._world_file, scenario_hash=scenario_hash, design=design, random=self._random
                )
                play_state = SqlitePlayStateStore.open(self._world_file)
                self._random.restore(_kept_random_state(self._store))
            else:
                self._store = SqliteWorldStore.create_on(
                    self._world_file,
                    world_id=world,
                    scenario=scenario_path.stem,
                    scenario_hash=scenario_hash,
                    design=design,
                    random=self._random,
                )
                play_state = SqlitePlayStateStore.create(self._world_file)
        except BaseException:
            self._world_file.close()
            raise
        self._distributor = distributor = CommittedEventsDistributor()
        scope = CommandScope(self._store, distributor)
        self._scope = scope

        self.memory_writing = MemoryWritingOnThreads(
            wait_limit_seconds=settings.writing_wait_limit_seconds,
            workers=settings.writing_workers,
            max_pending=settings.writing_max_pending,
        )
        beings_file = ":memory:" if beings_path is None else beings_path
        try:
            self._beings_store = (
                SqliteBeingStore.open(beings_file) if resuming else SqliteBeingStore.create(beings_file)
            )
        except BaseException:
            self._world_file.close()
            raise
        self._forgotten = RangesForgottenWithoutBackstory(world)
        self._being_scope = being_scope = BeingScope(self._beings_store, self._hand_off_being_events)
        self.memory_writing.write_with(
            backstory_writer=LabeledBackstoryWriter(writers.backstory_writer, label_for=self._label_for_persona),
            episode_writer=LabeledEpisodeWriter(writers.episode_writer, label_for=self._label_for_persona),
            scope=being_scope,
        )

        self._play_scope = play_scope = PlayScope(play_state, self._hand_off_play_state_events)
        self._finished_turns = 0
        self._failed_choices: list[str] = []
        self._turn_round_dispatcher: EventDispatcher[None] = EventDispatcher(failure_observer=_failed_handing_off)
        self._turn_round_dispatcher.register_after_commit(
            ObservationPassedOnEvent,
            PassObservationToBeingHandler(play_scope, PerceiveObservation(being_scope)).handle,
            channel=DeliveryChannel.OBSERVATION,
            guarantee=DeliveryGuarantee.DURABLE_RETRY,
        )

        observation_exit = ObservationExit(
            world, day_night, design.clock_wording, HandObservationToBeing(world, play_scope)
        )
        deliver_perception = DeliverPerception(
            scope, observation_exit, ObservationsWritten(observation_exit, self._capture)
        )
        distributor.register_receiver(DeliverPerceptionOfCommittedEvents(scope, design, deliver_perception))
        _register_perception_handlers(distributor, scope, design, deliver_perception, observation_exit)
        distributor.register_handler(
            PersonLearnedNameEvent,
            TellNameLearnedHandler(HandLearnedNameToBeing(world, play_scope, LearnNameOfAcquaintance(being_scope))),
        )
        _register_world_reactions(distributor, scope, design)
        self._refused_actions = _RefusedActionsCounted()
        distributor.register_handler(ActionAttemptFailedEvent, self._refused_actions)
        self._outcomes = OutcomesInOrderDecided()
        distributor.register_receiver(self._outcomes)
        self._misfit_choices = _MisfitChoicesCounted()

        self._start = StartPlaySession(
            open_world=OpenWorld(self._store),
            name_person=NamePerson(scope),
            brief=BriefEnteringPerson(design),
            prepare_being=PrepareBeing(being_scope),
            enter_environment=EnterEnvironment(being_scope),
            scope=play_scope,
        )
        self._start_command = StartPlaySessionCommand(
            open_world=OpenWorldCommand(world_id=world, design=design),
            environment_name=design.introduction.title.text,
            roles=roles_from_scenario(scenario),
            casting=casting_by_person_name(scenario),
            round_limit=RoundCount(round_limit),
            wake_waiting_after=RoundCount(settings.wake_waiting_after_rounds),
        )
        self._choice_results = ChoiceResultsWritten(self._capture)
        index_shown = settings.episode_index_enabled
        steps = BeingTurnSteps(
            world=world,
            scope=play_scope,
            being_tools=OfferedBeingTools(
                inner_thought=_INNER_THOUGHT,
                memo=MEMO_FIELD_NAME if settings.memo_tools_enabled else None,
                episode_recall=_EPISODE_RECALL if index_shown else None,
                episode_index_revision=_EPISODE_INDEX_REVISION if index_shown else None,
                episode_index_shown=index_shown,
                memo_known_source_offered=True,
            ),
            closing=Closing(instruction=design.working_memory_texts.closing),
            recent_events_preamble=design.working_memory_texts.recent_events_preamble,
            describe_scene=DescribeScene(scope, design),
            mark_body_as_shown=MarkBodyAsShown(scope),
            offer_choices=OfferActionChoices(scope, design),
            tell_time=TellCurrentTime(scope, day_night, design.clock_wording),
            choose_action=LabeledChooseAction(
                ChooseAction(
                    scope=being_scope,
                    completion=self._choosing,
                    episode_index_limit=settings.episode_index_limit,
                    recall_limit=settings.episode_recall_max_handles,
                    writing_in_background=self.memory_writing,
                    unoffered_tools=self._misfit_choices,
                ),
                label_for=self._label_for_being,
            ),
            take_chosen_action=TakeChosenAction(
                scope, design, SettleWorldConditions(scope, design), misfits=self._misfit_choices
            ),
            describe_taken=DescribeActionTaken(world, scope, design, day_night),
            receive_taken=ReceiveActionTaken(being_scope),
            end_being_turn=EndBeingTurn(being_scope),
            choice_results=self._choice_results,
        )
        self._world_has_ended = WorldHasEnded(scope)
        self._play_rounds = PlayRounds(
            scope=play_scope,
            # 同じシードで同じ並びを再現したいとき (fuzz) は、返事の順にスレッドの都合が入らないよう 1 人ずつ頼む
            turn_takers=BeingsTakingTurnsAtOnce(steps, max_thinking=settings.turn_parallel_workers)
            if turns_at_once
            else BeingsTakingTurnsOneByOne(steps),
            check_readiness=CheckReadinessToAct(scope),
            world_has_ended=self._world_has_ended,
            accept_time_passage=AcceptWorldTimePassage(scope, design),
        )
        self._end_play = EndPlaySession(
            scope=play_scope,
            leave_environment=LeaveEnvironment(
                scope=being_scope,
                writing_in_background=self.memory_writing,
                write_episodes=WriteEpisodesOnLeaving(
                    being_scope, LabeledEpisodeWriter(writers.episode_writer, label_for=self._label_for_persona)
                ),
            ),
        )
        self._resume = ResumePlaySession(scope=play_scope, enter_environment=EnterEnvironment(being_scope))
        self._resuming = resuming
        self._more_rounds = RoundCount(round_limit)
        self._closed_rounds_at_start: int | None = None
        if resuming:
            try:
                self._closed_rounds_at_start = self._resumable_from()
                # 中断した巡りを続けるときは巡りを開かないので、開いたときに覚える tick を、ここで覚える
                self._last_tick = self._closed_rounds_at_start
            except BaseException:
                self._world_file.close()
                self._beings_store.close()
                raise

    def play(self, *, prompts: CountedPromptSink | None = None, run_id: str = "") -> GameWorldPlayResult:
        if prompts is not None:
            self._capture.attach(prompts, run_id)
        try:
            if self._resuming:
                self._resume(ResumePlaySessionCommand(self.world, self._more_rounds))
            else:
                self._start(self._start_command)
            roles = self._start_command.roles
            beings = self._play_scope.run(
                lambda session: {role.person: session.casts().get(self.world).being_of(role.person) for role in roles}
            )
            self._people_by_name = {
                role.being_name: (role.person, beings[role.person], number)
                for number, role in enumerate(roles, start=1)
            }
            stopped = self._play_rounds(PlayRoundsCommand(self.world))
            for discarded in stopped.discarded:
                self._choice_results.discarded(discarded)
            stopped_as = self._stopped_as(stopped)
            left_environment: tuple[PersonLeftEnvironment, ...] = ()
            if stopped_as is RoundsStoppedAs.ENDED:
                left_environment = self._end_play(EndPlaySessionCommand(self.world))
            # 書き終わった書き起こしを記憶に入れる。ここで不具合が見つかった run を続きから回させないよう、止め方より先に行う
            self.memory_writing.shutdown()
            # 止め方は続きから回せることを示す最後の印なので、続きに要る乱数の状態を先に残す
            self._store.keep_random_state(self._random.state())
            self._play_scope.run(lambda session: session.turn_rounds().get(self.world).stop(stopped_as))
            last_tick = self._scope.read(lambda facts: facts.now())
        except BaseException:
            # 書き終わった書き起こしは捨てない。不具合は見つけたときにログに残るので、止まった本当の理由を隠さない
            with suppress(MemoryWritingDefect):
                self.memory_writing.shutdown()
            raise
        finally:
            try:
                self._world_file.close()
            finally:
                self._beings_store.close()
        resent = self._choosing.resent_choices()
        return GameWorldPlayResult(
            stopped=stopped,
            last_tick=last_tick,
            finished_turns=self._finished_turns,
            failed_choices=tuple(self._failed_choices),
            writing_failures=_with_leaving_failures(self.memory_writing.failures(), left_environment),
            llm_calls_recorded=0 if self._capture.sink is None else self._capture.sink.recorded,
            choices_resent_without_thinking=resent.resent,
            resent_choices_still_without_a_move=resent.still_without_a_move,
            llm_calls_not_recorded=0 if self._capture.sink is None else self._capture.sink.failed,
            choice_results_recorded=0 if self._capture.sink is None else self._capture.sink.turn_results_recorded,
            choice_results_not_recorded=0 if self._capture.sink is None else self._capture.sink.turn_results_failed,
            observations_recorded=0 if self._capture.sink is None else self._capture.sink.observations_recorded,
            observations_not_recorded=0 if self._capture.sink is None else self._capture.sink.observations_failed,
            aux_llm_calls_recorded=0 if self._writers.aux_calls is None else self._writers.aux_calls.recorded,
            aux_llm_calls_not_recorded=0 if self._writers.aux_calls is None else self._writers.aux_calls.failed,
            forgotten_without_backstory=self._forgotten_by_person(),
            outcomes_decided=self._outcomes.decided,
            left_environment=left_environment,
            late_ranges_dropped=self._late_ranges_dropped(),
            stopped_as=stopped_as,
            closed_rounds_at_start=self._closed_rounds_at_start,
            refused_handlers=self._distributor.refused_handlers,
            refused_actions=dict(self._refused_actions.counts),
            misfit_choices=dict(self._misfit_choices.counts),
        )

    def _resumable_from(self) -> int:
        # 世界と Being は別のファイルで別々に確定するので、同じ所まで進んだ 2 つかを確かめてから続ける (persistence.md)
        if self._store.world_id != self.world:
            raise ResumeRefusedError(
                f"world.sqlite holds {self._store.world_id.value}, but this scenario plays {self.world.value}"
            )
        try:
            members, rounds = self._play_scope.run(self._cast_and_rounds_to_resume)
        except (CastNotFoundException, TurnRoundsNotFoundException) as missing:
            raise ResumeRefusedError(f"world.sqlite has no play state for {self.world.value}: {missing}") from missing
        if rounds.stopped_as is None:
            raise ResumeRefusedError(
                "world.sqlite was not stopped; a run that broke off in the middle of a round is not resumed"
            )
        if self._world_has_ended(WorldHasEndedCommand()):
            raise ResumeRefusedError(f"the world has ended in {self.world.value}; there is nothing left to resume")
        if rounds.open_round is not None and rounds.stopped_as is RoundsStoppedAs.ENDED:
            raise ResumeRefusedError(
                f"world.sqlite was stopped in the middle of round {rounds.open_round.number}; "
                "only a run stopped between rounds or interrupted can be resumed"
            )
        closed = rounds.closed_rounds
        cast_names = {member.being_id: member.being_name for member in members}
        stored_ids = self._beings_store.being_ids()
        if stored_ids != cast_names.keys():
            raise ResumeRefusedError(
                f"the cast in world.sqlite is {sorted(b.value for b in cast_names)}, "
                f"but beings.sqlite holds {sorted(b.value for b in stored_ids)}"
            )
        stored_names = self._being_scope.run(
            lambda session: {being_id: session.beings().get(being_id).persona.name for being_id in stored_ids}
        )
        if stored_names != cast_names:
            raise ResumeRefusedError(
                f"the cast in world.sqlite names {cast_names}, but beings.sqlite names {stored_names}"
            )
        checkpoint = self._beings_store.checkpoint()
        if checkpoint != str(closed):
            raise ResumeRefusedError(
                f"world.sqlite has closed {closed} rounds, but beings.sqlite has closed {checkpoint} rounds"
            )
        return closed

    def _cast_and_rounds_to_resume(self, session: PlayStateSession) -> tuple[tuple[CastMember, ...], TurnRoundsMemento]:
        return session.casts().get(self.world).members(), session.turn_rounds().get(self.world).memento()

    def _stopped_as(self, stopped: PlayStopped) -> RoundsStoppedAs:
        match stopped.reason:
            case WorldEnded():
                return RoundsStoppedAs.ENDED
            case ChoosingKeptFailing() | ChoosingRefusedForPayment():
                # 世界は続いているので、環境を離れさせない。離れさせると、落ちている LLM に書き起こしまで頼むことになる
                return RoundsStoppedAs.INTERRUPTED
            case RoundLimitReached():
                return RoundsStoppedAs.INTERRUPTED if self._interrupts_at_round_limit else RoundsStoppedAs.ENDED
            case _:
                assert_never(stopped.reason)

    def watch_committed_events(self, receiver: CommittedEventsReceiver) -> None:
        self._distributor.register_receiver(receiver)

    def forward_aux_calls(self, forward: Callable[[AuxLlmCall], None]) -> None:
        if self._writers.aux_calls is not None:
            self._writers.aux_calls.forward_to(forward)

    def _label_for_being(self, being_id: BeingId, purpose: str) -> LlmCallLabel:
        for name, (person, known, number) in self._people_by_name.items():
            if known == being_id:
                return LlmCallLabel(person, name, number, being_id, self.now().value, purpose)
        raise LookupError(f"no person is played by {being_id.value}")

    def _label_for_persona(self, persona: Persona, purpose: str) -> LlmCallLabel:
        person, being_id, number = self._people_by_name[persona.name]
        return LlmCallLabel(person, persona.name, number, being_id, self._last_tick, purpose)

    def _late_ranges_dropped(self) -> dict[PersonId, int]:
        dropped = self.memory_writing.already_written_ranges()
        return {
            person: dropped[being_id] for person, being_id, _ in self._people_by_name.values() if being_id in dropped
        }

    def _forgotten_by_person(self) -> tuple[tuple[PersonId, RangeForgottenWithoutBackstory], ...]:
        people = {being_id: person for person, being_id, _ in self._people_by_name.values()}
        return tuple((people[one.being_id], one) for one in self._forgotten.ranges)

    def now(self) -> WorldTick:
        return self._scope.read(lambda facts: facts.now())

    def _hand_off_being_events(self, events: Sequence[DomainEvent]) -> None:
        self._forgotten.receive(events, at_world_tick=self._last_tick)
        # 登録していない種類は配り手が素通りする
        self.memory_writing.handoff(events)

    def _hand_off_play_state_events(self, events: Sequence[DomainEvent]) -> None:
        for event in events:
            if isinstance(event, RoundOpenedEvent):
                self._last_tick = event.round - 1
            if isinstance(event, RoundClosedEvent):
                # 世界と Being は別のファイルなので、開き直すときに、閉じた巡りの数が両方で合うかを確かめる
                self._beings_store.mark_checkpoint(str(event.round))
            if not isinstance(event, TurnFinishedEvent):
                continue
            self._finished_turns += 1
            # 選べなかった理由は、続けば遊びの進行が止めるので、run のあいだに際限なくは増えない
            if isinstance(event.outcome, ChoiceFailed) and len(self._failed_choices) < _FAILED_CHOICES_KEPT:
                self._failed_choices.append(event.outcome.reason)
        self._turn_round_dispatcher.handoff(events)


def _with_leaving_failures(
    failures: dict[str, int], left_environment: tuple[PersonLeftEnvironment, ...]
) -> dict[str, int]:
    not_written = sum(1 for left in left_environment if left.left.episodes.not_written_because is not None)
    return failures if not_written == 0 else {**failures, "leaving_writing_failed": not_written}
