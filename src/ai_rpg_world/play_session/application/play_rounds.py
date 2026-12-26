from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, Union, final

from typing_extensions import assert_never

from ai_rpg_world.being.application.choose_action import ActionChoosingCallFailed, LlmExchange
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.check_readiness_to_act import (
    CheckReadinessToAct,
    CheckReadinessToActCommand,
)
from ai_rpg_world.game_world.application.world_has_ended import WorldHasEnded, WorldHasEndedCommand
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import ReadinessToAct
from ai_rpg_world.play_session.application.play_state_store import PlayScope, PlayStateSession
from ai_rpg_world.play_session.domain.turn_rounds import ReasonToStop, TurnOutcome

_logger = logging.getLogger(__name__)


@final
@dataclass(frozen=True)
class FinishedTurn:
    person: PersonId
    outcome: TurnOutcome


@final
@dataclass(frozen=True)
class TurnRefusedForPayment:
    person: PersonId
    reason: str


TakenTurn = Union[FinishedTurn, TurnRefusedForPayment]


@final
@dataclass(frozen=True)
class DiscardedChoice:
    """``exchange`` は返ってきた LLM とのやりとり。呼ぶ前に取り消したか、呼び出しが落ちたときは None。"""

    person: PersonId
    exchange: LlmExchange | None
    failure: ActionChoosingCallFailed | None


class TurnsInProgress(Protocol):
    def __iter__(self) -> Iterator[TakenTurn]: ...

    def let_go(self) -> tuple[DiscardedChoice, ...]:
        """残りの人の行為は世界に送らず、まだ返っていない選択を捨てる。何度呼んでもよい。"""


class TurnTakers(Protocol):
    def take_turns(self, people: Sequence[PersonId]) -> TurnsInProgress: ...


@final
@dataclass(frozen=True)
class WorldEnded:
    pass


@final
@dataclass(frozen=True)
class ChoosingRefusedForPayment:
    reasons: tuple[str, ...]


@final
@dataclass(frozen=True)
class PlayStopped:
    reason: WorldEnded | ChoosingRefusedForPayment | ReasonToStop
    discarded: tuple[DiscardedChoice, ...] = ()


@final
@dataclass(frozen=True)
class PlayRoundsCommand:
    world: WorldId


@final
class PlayRounds:
    def __init__(
        self,
        *,
        scope: PlayScope,
        turn_takers: TurnTakers,
        check_readiness: CheckReadinessToAct,
        world_has_ended: WorldHasEnded,
        accept_time_passage: AcceptWorldTimePassage,
    ) -> None:
        self._scope = scope
        self._turn_takers = turn_takers
        self._check_readiness = check_readiness
        self._world_has_ended = world_has_ended
        self._accept_time_passage = accept_time_passage

    def __call__(self, command: PlayRoundsCommand) -> PlayStopped:
        people = self._scope.run(lambda session: session.casts().get(command.world).people())
        while True:
            if self._world_has_ended(WorldHasEndedCommand()):
                return PlayStopped(WorldEnded())
            reason = self._scope.run(lambda session: session.turn_rounds().get(command.world).reason_to_stop())
            if reason is not None:
                return PlayStopped(reason)
            stopped = self._play_one_round(command.world, people)
            if stopped is not None:
                return stopped

    def _play_one_round(self, world: WorldId, people: tuple[PersonId, ...]) -> PlayStopped | None:
        readiness = self._check_readiness(CheckReadinessToActCommand(people))
        due = self._scope.run(lambda session: _opened_round(session, world, readiness))
        turns = self._turn_takers.take_turns(due)
        refused: list[str] = []
        try:
            for taken in turns:
                match taken:
                    case TurnRefusedForPayment():
                        # 考え終えたほかの人の手は打たせ、断られた人の手番だけを巡りに残す (D2761)
                        refused.append(taken.reason)
                        self._scope.run(lambda session: session.turn_rounds().get(world).leave_turn_due(taken.person))
                        continue
                    case FinishedTurn():
                        # 選べない失敗が続いても、続きから回せるよう、ここでは止めずに巡りを閉じる。止めるかは次の巡りの前に問う (#2433)
                        self._scope.run(
                            lambda session: session.turn_rounds().get(world).finish_turn(taken.person, taken.outcome)
                        )
                    case _:
                        assert_never(taken)
                if self._world_has_ended(WorldHasEndedCommand()):
                    return PlayStopped(WorldEnded(), turns.let_go())
        except BaseException:
            # 手放すときの失敗で、止まった本当の理由を上書きしない
            try:
                turns.let_go()
            except Exception:
                _logger.exception("letting go of the remaining turns failed while stopping on an error")
            raise
        # 手番が残った巡りは閉じられないので、時間を進めずに止める。残りの手番は続きから回す
        if refused:
            return PlayStopped(ChoosingRefusedForPayment(tuple(refused)))
        # 巡りは世界の tick と 1 対 1 に進むので、巡りを閉じることと時間を進めることを 1 つの確定にする (#2346)。
        # 断られるのは世界が終わっていたときだけなので、返事ではなく次の巡りの前の問いで止める
        self._accept_time_passage(
            AcceptWorldTimePassageCommand(
                with_changes=self._scope.with_the_world(lambda session: session.turn_rounds().get(world).close_round())
            )
        )
        return None


def _opened_round(
    session: PlayStateSession, world: WorldId, readiness: Mapping[PersonId, ReadinessToAct]
) -> tuple[PersonId, ...]:
    rounds = session.turn_rounds().get(world)
    rounds.take_up_round(readiness)
    return rounds.due_turns()
