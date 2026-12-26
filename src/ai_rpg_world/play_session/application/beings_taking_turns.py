from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from functools import partial
from typing import Protocol, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingRefusedForPayment,
    ActionChosen,
    ActionNotChosen,
    ActionPrompt,
    ActionThought,
    ChooseActionCommand,
    TurnSpentRecalling,
    TurnSpentRevisingIndex,
)
from ai_rpg_world.being.application.end_being_turn import EndBeingTurn, EndBeingTurnCommand
from ai_rpg_world.being.application.receive_action_taken import ReceiveActionTaken, ReceiveActionTakenCommand
from ai_rpg_world.being.contract import OfferedBeingTools, Orientation
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.working_memory import Closing
from ai_rpg_world.game_world.application.describe_action_taken import (
    ActionTakenForActor,
    DescribeActionTaken,
    DescribeActionTakenCommand,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.mark_body_as_shown import MarkBodyAsShown, MarkBodyAsShownCommand
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices, OfferActionChoicesCommand
from ai_rpg_world.game_world.application.take_chosen_action import (
    ReplyToChosenAction,
    TakeChosenAction,
    TakeChosenActionCommand,
)
from ai_rpg_world.game_world.application.tell_current_time import TellCurrentTime, TellCurrentTimeCommand
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.application.play_rounds import (
    DiscardedChoice,
    FinishedTurn,
    TakenTurn,
    TurnRefusedForPayment,
    TurnsInProgress,
)
from ai_rpg_world.play_session.application.play_state_store import PlayScope
from ai_rpg_world.play_session.domain.cast import Cast
from ai_rpg_world.play_session.domain.turn_rounds import (
    Acted,
    ChoiceFailed,
    ChoseNoAction,
    TurnOutcome,
    Waited,
)

ChoiceKeptFromWorld = TurnSpentRecalling | TurnSpentRevisingIndex | ActionNotChosen
ChoiceOutcome = ActionChosen | ChoiceKeptFromWorld


class ChoosingAction(Protocol):
    def execute(self, command: ChooseActionCommand) -> ChoiceOutcome: ...

    def prompt(self, command: ChooseActionCommand) -> ActionPrompt: ...

    def think(self, prompt: ActionPrompt) -> ActionThought: ...

    def settle(self, thought: ActionThought) -> ChoiceOutcome: ...


class ChoiceResultsReceiver(Protocol):
    def handed_to_world(
        self, person: PersonId, chosen: ActionChosen, reply: ReplyToChosenAction, shown: ActionTakenForActor
    ) -> None: ...

    def kept_from_world(self, person: PersonId, chosen: ChoiceKeptFromWorld) -> None: ...

    def choosing_failed(self, person: PersonId, error: ActionChoosingCallFailed) -> None: ...


@final
class BeingTurnSteps:
    def __init__(
        self,
        *,
        world: WorldId,
        scope: PlayScope,
        being_tools: OfferedBeingTools,
        closing: Closing,
        recent_events_preamble: str,
        describe_scene: DescribeScene,
        mark_body_as_shown: MarkBodyAsShown,
        offer_choices: OfferActionChoices,
        tell_time: TellCurrentTime,
        choose_action: ChoosingAction,
        take_chosen_action: TakeChosenAction,
        describe_taken: DescribeActionTaken,
        receive_taken: ReceiveActionTaken,
        end_being_turn: EndBeingTurn,
        choice_results: ChoiceResultsReceiver,
    ) -> None:
        self.world = world
        self._scope = scope
        self._being_tools = being_tools
        self._closing = closing
        self._recent_events_preamble = recent_events_preamble
        self._describe_scene = describe_scene
        self._mark_body_as_shown = mark_body_as_shown
        self._offer_choices = offer_choices
        self._tell_time = tell_time
        self._choose_action = choose_action
        self._take_chosen_action = take_chosen_action
        self._describe_taken = describe_taken
        self._receive_taken = receive_taken
        self._end_being_turn = end_being_turn
        self._choice_results = choice_results

    def being_of(self, person: PersonId) -> BeingId:
        return self._scope.run(lambda session: session.casts().get(self.world).being_of(person))

    def begin_choosing(self, people: Sequence[PersonId]) -> tuple[tuple[PersonId, ActionPrompt], ...]:
        # 全員が巡りの頭の同じ世界を見て選ぶよう、誰かの行為を確定させる前に全員の場面を組む
        prompts = tuple((person, self._choose_action.prompt(self._command_for(person))) for person in people)
        self._scope.run(lambda session: session.turn_rounds().get(self.world).begin_choosing(people))
        return prompts

    def think(self, prompt: ActionPrompt) -> ActionThought:
        return self._choose_action.think(prompt)

    def take_turn(self, person: PersonId, thinking: Callable[[], ActionThought]) -> TakenTurn:
        # LLM の呼び出しの失敗だけを、選べなかったターンとして数える。それ以外の例外は世界か記憶の不具合なので、隠さずに run を止める
        try:
            thought = self._thought_of(person, thinking)
        except ActionChoosingRefusedForPayment as refusal:
            # 手番は始まらなかったので、Being のターンも終えない
            self._choice_results.choosing_failed(person, refusal)
            return TurnRefusedForPayment(person, str(refusal))
        except ActionChoosingCallFailed as error:
            outcome: TurnOutcome = self._choosing_failed(person, error)
        else:
            outcome = self._carry_out(person, self._choose_action.settle(thought))
        self._end_being_turn.execute(EndBeingTurnCommand(self.being_of(person)))
        return FinishedTurn(person, outcome)

    def _thought_of(self, person: PersonId, thinking: Callable[[], ActionThought]) -> ActionThought:
        # 預かるのは考えているあいだに届いた観測だけなので、行為を世界に渡す前に考え終えたことにする
        try:
            return thinking()
        finally:
            self._finish_choosing(person)

    def _command_for(self, person: PersonId) -> ChooseActionCommand:
        being_id, orientation, imposed_goal = self._scope.run(
            lambda session: _cast_for_choosing(session.casts().get(self.world), person)
        )
        command = ChooseActionCommand(
            being_id=being_id,
            orientation=orientation,
            being_tools=self._being_tools,
            imposed_goal=imposed_goal,
            scene=self._describe_scene(DescribeSceneCommand(person)),
            closing=self._closing,
            recent_events_preamble=self._recent_events_preamble,
            choices=self._offer_choices(OfferActionChoicesCommand(person)),
            now=self._tell_time(TellCurrentTimeCommand()),
        )
        # 「前回」は、この人に最後に渡した場面の値にする。LLM の呼び出しが落ちても場面は渡したので、選ぶ前に覚える
        self._mark_body_as_shown(MarkBodyAsShownCommand(person))
        return command

    def _carry_out(self, person: PersonId, chosen: ChoiceOutcome) -> TurnOutcome:
        if not isinstance(chosen, ActionChosen):
            self._choice_results.kept_from_world(person, chosen)
            return ChoseNoAction()
        taken = self._take_chosen_action(TakeChosenActionCommand(person, chosen.move))
        # Being が世界に渡さなかった引数の警告も、世界の警告と同じ時刻と順で、行動の行のすぐ後に並べる
        reply = taken.warned((*chosen.warnings, *taken.warnings))
        described = self._describe_taken(DescribeActionTakenCommand(reply=reply, call_id=chosen.move.call_id))
        # 本人が知ったことは巡りに預けずに渡す。自分の行為に返ってきた知らせで、ターンを回させないため
        self._receive_taken.execute(
            ReceiveActionTakenCommand(
                being_id=self.being_of(person),
                taken=described.taken,
                noticed=described.noticed,
                warnings=described.warnings,
                said=described.said,
            )
        )
        self._choice_results.handed_to_world(person, chosen, reply, described)
        return Waited() if reply.was_waiting() else Acted()

    def _choosing_failed(self, person: PersonId, error: ActionChoosingCallFailed) -> ChoiceFailed:
        self._choice_results.choosing_failed(person, error)
        return ChoiceFailed(str(error))

    def _finish_choosing(self, person: PersonId) -> None:
        self._scope.run(lambda session: session.turn_rounds().get(self.world).finish_choosing(person))


def _cast_for_choosing(cast: Cast, person: PersonId) -> tuple[BeingId, Orientation, str | None]:
    return cast.being_of(person), cast.orientation_of(person), cast.entry_of(person).imposed_goal


@final
class BeingsTakingTurnsOneByOne:
    def __init__(self, steps: BeingTurnSteps) -> None:
        self._steps = steps

    def take_turns(self, people: Sequence[PersonId]) -> TurnsInProgress:
        return _TurnsOneByOne(self._steps, people)


@final
class _TurnsOneByOne:
    def __init__(self, steps: BeingTurnSteps, people: Sequence[PersonId]) -> None:
        self._steps = steps
        self._people = tuple(people)
        self._not_asked: deque[tuple[PersonId, ActionPrompt]] = deque()

    def __iter__(self) -> Iterator[TakenTurn]:
        self._not_asked = deque(self._steps.begin_choosing(self._people))
        while self._not_asked:
            person, prompt = self._not_asked.popleft()
            yield self._steps.take_turn(person, partial(self._steps.think, prompt))

    def let_go(self) -> tuple[DiscardedChoice, ...]:
        discarded = tuple(DiscardedChoice(person=person, exchange=None, failure=None) for person, _ in self._not_asked)
        self._not_asked.clear()
        return discarded


@final
class BeingsTakingTurnsAtOnce:
    def __init__(self, steps: BeingTurnSteps, *, max_thinking: int | None = None) -> None:
        if max_thinking is not None and max_thinking < 1:
            raise ValueError(f"max_thinking must be >= 1, got {max_thinking}")
        self._steps = steps
        self._max_thinking = max_thinking

    def take_turns(self, people: Sequence[PersonId]) -> TurnsInProgress:
        return _TurnsAtOnce(self._steps, people, self._max_thinking)


@final
class _TurnsAtOnce:
    def __init__(self, steps: BeingTurnSteps, people: Sequence[PersonId], max_thinking: int | None) -> None:
        self._steps = steps
        self._people = tuple(people)
        self._max_thinking = max_thinking
        self._executor: ThreadPoolExecutor | None = None
        self._thinking: dict[Future[ActionThought], PersonId] = {}
        self._let_go = False

    def __iter__(self) -> Iterator[TakenTurn]:
        prompts = self._steps.begin_choosing(self._people)
        if prompts:
            self._executor = ThreadPoolExecutor(
                max_workers=min(len(prompts), self._max_thinking or len(prompts)), thread_name_prefix="being_thinking"
            )
            self._thinking = {self._executor.submit(self._steps.think, prompt): person for person, prompt in prompts}
        if self._executor is None:
            return
        try:
            for future in as_completed(tuple(self._thinking)):
                person = self._thinking.pop(future)
                yield self._steps.take_turn(person, future.result)
        finally:
            self._executor.shutdown(wait=False)

    def let_go(self) -> tuple[DiscardedChoice, ...]:
        if self._let_go:
            return ()
        self._let_go = True
        for future in self._thinking:
            future.cancel()
        discarded = tuple(_discarded(person, future) for future, person in self._thinking.items())
        self._thinking = {}
        if self._executor is not None:
            self._executor.shutdown(wait=True)
        return discarded


def _discarded(person: PersonId, future: Future[ActionThought]) -> DiscardedChoice:
    if future.cancelled():
        return DiscardedChoice(person=person, exchange=None, failure=None)
    # 走っている呼び出しは止められないので、返るまで待つ。待たないと、遊びを終えたあとに返事が届く
    error = future.exception()
    if isinstance(error, ActionChoosingCallFailed):
        return DiscardedChoice(person=person, exchange=None, failure=error)
    if error is not None:
        raise error
    return DiscardedChoice(person=person, exchange=future.result().exchange, failure=None)
