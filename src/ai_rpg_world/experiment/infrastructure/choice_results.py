from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, final

from typing_extensions import assert_never

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChosen,
    ActionNotChosen,
    TurnSpentRecalling,
    TurnSpentRevisingIndex,
)
from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import ActionTaken, Observation
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm_call_capture import LlmCallCapture
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.describe_action_taken import ActionTakenForActor
from ai_rpg_world.game_world.application.take_chosen_action import ReplyToChosenAction, TurnGuidance
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.play_session.application.beings_taking_turns import ChoiceKeptFromWorld, ChoiceResultsReceiver
from ai_rpg_world.play_session.application.play_rounds import DiscardedChoice

DONE = "DONE"
REFUSED = "REFUSED"
MISFIT = "MISFIT"
UNOFFERED_TOOL = "UNOFFERED_TOOL"
OWN_TOOL_DONE = "OWN_TOOL_DONE"
OWN_TOOL_REFUSED = "OWN_TOOL_REFUSED"
NO_TOOL_CALL = "NO_TOOL_CALL"
CALL_FAILED = "CALL_FAILED"
CUT_OFF_AND_RESENT = "CUT_OFF_AND_RESENT"
NOT_SENT_TO_WORLD = "NOT_SENT_TO_WORLD"
OUTCOMES = frozenset(
    {
        DONE,
        REFUSED,
        MISFIT,
        UNOFFERED_TOOL,
        OWN_TOOL_DONE,
        OWN_TOOL_REFUSED,
        NO_TOOL_CALL,
        CALL_FAILED,
        CUT_OFF_AND_RESENT,
        NOT_SENT_TO_WORLD,
    }
)


@final
@dataclass(frozen=True, kw_only=True)
class _ChoiceResult:
    outcome: str
    tool: str | None = None
    action_kind: str | None = None
    reason_code: str | None = None
    taken: ActionTaken | None = None
    noticed: Observation | None = None
    warnings: tuple[Observation, ...] = ()
    said: tuple[Observation, ...] = ()

    def fields(self) -> Mapping[str, Any]:
        return {
            "outcome": self.outcome,
            "tool": self.tool,
            "action_kind": self.action_kind,
            "reason_code": self.reason_code,
            "action_summary": None
            if self.taken is None
            else self.taken.with_people_named(text_naming_people).summary_text(),
            "noticed": None if self.noticed is None else _shown(self.noticed),
            "warnings": [_shown(warning) for warning in self.warnings],
            "said": [_shown(words) for words in self.said],
        }


@final
class ChoiceResultsWritten(ChoiceResultsReceiver):
    """行動を選んだ LLM の呼び出しごとに、その選択がどうなったかを prompt_dataset に 1 行ずつ書く。"""

    def __init__(self, capture: LlmCallCapture) -> None:
        self._capture = capture

    def handed_to_world(
        self, person: PersonId, chosen: ActionChosen, reply: ReplyToChosenAction, shown: ActionTakenForActor
    ) -> None:
        outcome, action_kind, reason_code = _replied(reply)
        self._write(
            person,
            _ChoiceResult(
                outcome=outcome,
                tool=chosen.move.tool_name,
                action_kind=action_kind,
                reason_code=reason_code,
                taken=shown.taken,
                noticed=shown.noticed,
                warnings=shown.warnings,
                said=shown.said,
            ),
        )

    def kept_from_world(self, person: PersonId, chosen: ChoiceKeptFromWorld) -> None:
        outcome, tool = _kept(chosen)
        self._write(person, _ChoiceResult(outcome=outcome, tool=tool, taken=chosen.taken, noticed=chosen.noticed))

    def choosing_failed(self, person: PersonId, error: ActionChoosingCallFailed) -> None:
        self._write(person, _ChoiceResult(outcome=CALL_FAILED, reason_code=_root_error_type(error)))

    def discarded(self, choice: DiscardedChoice) -> None:
        if choice.failure is not None:
            self.choosing_failed(choice.person, choice.failure)
        elif choice.exchange is not None:
            call = choice.exchange.replies[-1].tool_call
            self._write(
                choice.person,
                _ChoiceResult(outcome=NOT_SENT_TO_WORLD, tool=None if call is None else call.tool_name),
            )

    def _write(self, person: PersonId, result: _ChoiceResult) -> None:
        calls = self._capture.take_choosing_calls(person)
        if calls is None:
            return
        *resent, last = calls.llm_call_ids
        whose = {"person_id": person.value, "character_name": calls.label.name}
        for llm_call_id in resent:
            self._capture.record_choice_result(
                calls.label, llm_call_id, {**whose, **_ChoiceResult(outcome=CUT_OFF_AND_RESENT).fields()}
            )
        self._capture.record_choice_result(calls.label, last, {**whose, **result.fields()})


def _replied(reply: ReplyToChosenAction) -> tuple[str, str | None, str | None]:
    match reply:
        case ActionDone():
            return DONE, reply.attempt.kind().value, None
        case ActionRefused():
            return REFUSED, reply.refusal.attempt.kind().value, reply.refusal.reason_code()
        case TurnGuidance():
            return MISFIT, None, None
        case _:
            assert_never(reply)


def _kept(chosen: ChoiceKeptFromWorld) -> tuple[str, str | None]:
    match chosen:
        case TurnSpentRecalling() | TurnSpentRevisingIndex():
            return OWN_TOOL_DONE if chosen.taken.accepted else OWN_TOOL_REFUSED, chosen.move.tool_name
        case ActionNotChosen(requested_tool=None):
            return NO_TOOL_CALL, None
        case ActionNotChosen():
            return UNOFFERED_TOOL, chosen.requested_tool
        case _:
            assert_never(chosen)


def _root_error_type(error: ActionChoosingCallFailed) -> str:
    # 例外の文は書かない。接続先の返事がそのまま入り、calls.jsonl の response.error にもある
    cause = error.__cause__
    if isinstance(cause, LlmApiCallException) and cause.cause is not None:
        return type(cause.cause).__name__
    return type(error if cause is None else cause).__name__


def _shown(observation: Observation) -> str:
    return observation.with_people_named(text_naming_people).body_without_people()
