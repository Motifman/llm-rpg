from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, final

from ai_rpg_world.being.application.choose_action import LlmExchange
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
class DiscardedChoice:
    """``exchange`` は返ってきた LLM とのやりとり。呼ぶ前に取り消したか、呼び出しが落ちたときは None。"""

    person: PersonId
    exchange: LlmExchange | None
    failure: str | None


class TurnsInProgress(Protocol):
    def __iter__(self) -> Iterator[FinishedTurn]: ...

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
class PlayStopped:
    reason: WorldEnded | ReasonToStop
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
        try:
            for finished in turns:
                reason = self._scope.run(lambda session: _finished_turn(session, world, finished))
                if reason is not None:
                    return PlayStopped(reason, turns.let_go())
                if self._world_has_ended(WorldHasEndedCommand()):
                    return PlayStopped(WorldEnded(), turns.let_go())
        except BaseException:
            # 手放すときの失敗で、止まった本当の理由を上書きしない
            try:
                turns.let_go()
            except Exception:
                _logger.exception("letting go of the remaining turns failed while stopping on an error")
            raise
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
    rounds.open_round(readiness)
    return rounds.due_turns()


def _finished_turn(session: PlayStateSession, world: WorldId, finished: FinishedTurn) -> ReasonToStop | None:
    rounds = session.turn_rounds().get(world)
    rounds.finish_turn(finished.person, finished.outcome)
    return rounds.reason_to_stop()
