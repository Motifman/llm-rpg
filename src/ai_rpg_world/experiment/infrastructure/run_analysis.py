from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any, final

from ai_rpg_world.being.application.recent_events_text import experience_lines
from ai_rpg_world.being.domain.short_term_memory import Attempt
from ai_rpg_world.being.infrastructure.persistence.short_term_memory_codec import ShortTermMemoryCodec
from ai_rpg_world.experiment.infrastructure.choice_results import (
    DONE,
    MISFIT,
    OWN_TOOL_DONE,
    OWN_TOOL_REFUSED,
    REFUSED,
    UNOFFERED_TOOL,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CHOOSING_ACTION
from ai_rpg_world.experiment.infrastructure.recorded_run import RecordedRun, read_recorded_run
from ai_rpg_world.game_world.domain.person.person_outcomes import Died, Undecided
from ai_rpg_world.game_world.infrastructure.persistence.person_outcomes_codec import PersonOutcomesCodec
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

PERFORMED = frozenset({DONE, OWN_TOOL_DONE})
TURNED_DOWN = frozenset({REFUSED, MISFIT, UNOFFERED_TOOL, OWN_TOOL_REFUSED})

_ACTION_PREFIX = "[行動]"
_NOT_THE_ACTION_ITSELF = frozenset({"inner_thought", "memo", "say_inline", "content", "expectation"})


@final
@dataclass(frozen=True, kw_only=True)
class Share:
    count: int
    total: int


@final
@dataclass(frozen=True, kw_only=True)
class RecordedCall:
    """``world_round`` は 1 から数えた巡り。記録の ``world_tick`` に 1 を足した数。"""

    anchor: str
    world_round: int
    person_id: str
    name: str
    phase: str
    tool: str | None
    arguments: Mapping[str, Any]
    result: Mapping[str, Any] | None
    system_text: str
    user_text: str
    metrics: Mapping[str, Any]
    written: Mapping[str, Any]
    learned: Sequence[str] = ()
    events_missing_before: bool = False

    @property
    def outcome(self) -> str | None:
        return None if self.result is None else self.result["outcome"]

    @property
    def speech(self) -> str | None:
        return self.arguments.get("content") or self.arguments.get("say_inline")

    @property
    def inner_thought(self) -> str | None:
        return self.arguments.get("inner_thought")

    @property
    def memo_changes(self) -> Sequence[Mapping[str, Any]]:
        memo = self.arguments.get("memo")
        return [change for change in memo if isinstance(change, dict)] if isinstance(memo, list) else []

    @property
    def chosen_values(self) -> Sequence[str]:
        return [str(value) for name, value in self.arguments.items() if name not in _NOT_THE_ACTION_ITSELF]

    @property
    def told(self) -> str | None:
        return None if self.result is None else self.result.get("noticed") or self.result.get("action_summary")


@final
@dataclass(frozen=True, kw_only=True)
class TurnedDownGroup:
    outcome: str
    reason_code: str | None
    told: str | None
    hands: Sequence[RecordedCall]

    def repeated_by(self) -> Mapping[str, int]:
        return {name: count for name, count in Counter(hand.name for hand in self.hands).items() if count > 1}


@final
@dataclass(frozen=True, kw_only=True)
class WidelyLearnedEvent:
    """``first_hand`` は、それを知って最初に選んだ手。誰も手を選ばないうちに run が終わったなら None。"""

    text: str
    people: int
    first_hand: RecordedCall | None


@final
@dataclass(frozen=True, kw_only=True)
class CallCosts:
    calls: int
    calls_with_cost: int
    cost_usd: float


@final
@dataclass(frozen=True, kw_only=True)
class RunAnalysis:
    """run 1 本の数。止めて再開した run は、``runs`` に古い順で並べ、つなげて数える。"""

    runs: Sequence[RecordedRun]
    earlier_run_not_found: str | None
    hands: Sequence[RecordedCall]
    writings: Sequence[RecordedCall]
    outcomes: Mapping[str, str] | None
    learned_after_last_hand: Mapping[str, Sequence[str]] | None

    @property
    def last_run(self) -> RecordedRun:
        return self.runs[-1]

    @property
    def calls(self) -> Sequence[RecordedCall]:
        return [*self.hands, *self.writings]

    @property
    def names(self) -> Mapping[str, str]:
        return {call.person_id: call.name for call in self.hands}

    @property
    def rounds(self) -> int:
        return max((hand.world_round for hand in self.hands), default=0)

    @property
    def elapsed_sec(self) -> float | None:
        known = [run.ending["elapsed_sec"] for run in self.runs if run.ending and run.ending.get("elapsed_sec")]
        return sum(known) if len(known) == len(self.runs) else None

    @property
    def hands_with_result(self) -> Sequence[RecordedCall]:
        return [hand for hand in self.hands if hand.result is not None]

    def share_of(self, outcomes: frozenset[str]) -> Share:
        known = self.hands_with_result
        return Share(count=sum(hand.outcome in outcomes for hand in known), total=len(known))

    def widely_learned_events(self) -> Sequence[WidelyLearnedEvent]:
        """人の半分以上 (2 人以上) が知った、ほかに同じ文の無い出来事。発言は、部屋の全員に届いて数が多いので除く。"""
        learners: dict[str, set[str]] = defaultdict(set)
        first_hands: dict[str, RecordedCall] = {}
        for hand in self.hands:
            for event in hand.learned:
                learners[event].add(hand.person_id)
                first_hands.setdefault(event, hand)
        for person_id, events in (self.learned_after_last_hand or {}).items():
            for event in events:
                learners[event].add(person_id)
        same_text = Counter(_without_time(event) for event in learners)
        speeches = {hand.speech for hand in self.hands if hand.speech}
        return [
            WidelyLearnedEvent(text=event, people=len(people), first_hand=first_hands.get(event))
            for event, people in learners.items()
            if len(people) >= max(2, len(self.names) / 2)
            and same_text[_without_time(event)] == 1
            and not any(speech in event for speech in speeches)
        ]

    def turned_down_groups(self) -> Sequence[TurnedDownGroup]:
        groups: dict[tuple[str, str | None, str | None], list[RecordedCall]] = defaultdict(list)
        for hand in self.hands_with_result:
            if hand.outcome in TURNED_DOWN and hand.result is not None:
                groups[hand.result["outcome"], hand.result.get("reason_code"), hand.told].append(hand)
        return [
            TurnedDownGroup(outcome=outcome, reason_code=reason, told=told, hands=hands)
            for (outcome, reason, told), hands in sorted(groups.items(), key=lambda group: -len(group[1]))
        ]

    def performed_right_after_turned_down(self) -> Share:
        followed = [
            after
            for person_id in self.names
            for before, after in pairwise([hand for hand in self.hands_with_result if hand.person_id == person_id])
            if before.outcome in TURNED_DOWN
        ]
        return Share(count=sum(hand.outcome in PERFORMED for hand in followed), total=len(followed))

    def hands_without_choice(self) -> Counter[str]:
        """道具を選ばずに終わった呼び出しの数。送り直した呼び出しも、送り直す前の分をここに数える。"""
        return Counter(str(hand.metrics.get("error_code") or "理由の記録なし") for hand in self.hands if not hand.tool)

    def token_total(self, name: str) -> int:
        return sum(call.metrics.get(name) or 0 for call in self.calls)

    def median_choosing_seconds(self) -> float | None:
        known = [hand.metrics["wall_latency_ms"] for hand in self.hands if hand.metrics.get("wall_latency_ms")]
        return median(known) / 1000 if known else None

    def results_without_call(self) -> int:
        known = {call["llm_call_id"] for run in self.runs for call in run.calls or ()}
        return sum(row["llm_call_id"] not in known for run in self.runs for row in run.choice_results or ())


def costs_of(calls: Sequence[RecordedCall]) -> CallCosts:
    known = [call.metrics["cost_usd"] for call in calls if call.metrics.get("cost_usd") is not None]
    return CallCosts(calls=len(calls), calls_with_cost=len(known), cost_usd=sum(known))


def conditions_of(analysis: RunAnalysis) -> Mapping[str, str]:
    conditions = analysis.last_run.conditions or {}
    git = conditions.get("git") or {}
    settings = conditions.get("runtime_config") or {}
    return {
        "シナリオ": Path(conditions.get("scenario_path") or "記録なし").name,
        "シナリオの hash": str(conditions.get("scenario_sha256") or "記録なし")[:12],
        "モデル": (settings.get("llm_values") or {}).get("LLM_MODEL") or settings.get("llm_client") or "記録なし",
        "profile": str(conditions.get("profile") or "記録なし"),
        "巡りの上限": " + ".join(
            str((run.conditions or {}).get("max_world_ticks") or "記録なし") for run in analysis.runs
        ),
        "commit": str(git.get("commit") or "記録なし")[:9] + (" (未コミットの変更あり)" if git.get("dirty") else ""),
    }


def analyze_run(run_dir: Path) -> RunAnalysis:
    runs, not_found = _chain_of(run_dir)
    hands: list[RecordedCall] = []
    writings: list[RecordedCall] = []
    seen_events: dict[str, list[str]] = {}
    for run in runs:
        system_texts = {row["system_prompt_id"]: row["content"] for row in run.system_prompts or ()}
        for row in run.calls or ():
            choosing = row["phase"] == CHOOSING_ACTION
            call = _call_of(run, row, system_texts, f"te{len(hands) + 1}" if choosing else f"kaki{len(writings) + 1}")
            if not choosing:
                writings.append(call)
                continue
            events = _recent_events_in(call.user_text)
            before = seen_events.get(call.person_id, [])
            seen_events[call.person_id] = events
            hands.append(_with_learned(call, before, events))
    return RunAnalysis(
        runs=runs,
        earlier_run_not_found=not_found,
        hands=hands,
        writings=writings,
        outcomes=_outcomes_in(runs[-1].run_dir / "world.sqlite"),
        learned_after_last_hand=_learned_after_last_hand(runs[-1].run_dir / "beings.sqlite"),
    )


def _chain_of(run_dir: Path) -> tuple[Sequence[RecordedRun], str | None]:
    runs = [read_recorded_run(run_dir)]
    while earlier := (runs[0].ending or {}).get("resumed_from"):
        candidates = [path for path in (Path(earlier), runs[0].run_dir.parent / Path(earlier).name) if path.is_dir()]
        if not candidates:
            return runs, Path(earlier).name
        runs.insert(0, read_recorded_run(candidates[0]))
    return runs, None


def _call_of(run: RecordedRun, row: Mapping[str, Any], systems: Mapping[str, str], anchor: str) -> RecordedCall:
    messages = row["prompt"]["messages"]
    result_row = run.result_row_of(row)
    output = row["output"] if isinstance(row["output"], dict) else {}
    arguments = output.get("arguments")
    choosing = row["phase"] == CHOOSING_ACTION
    return RecordedCall(
        anchor=anchor,
        world_round=row["world_tick"] + 1,
        person_id=row["being_id"],
        name=row["character_name"],
        phase=row["phase"],
        tool=(output.get("name") or output.get("tool")) if choosing else None,
        arguments=arguments if isinstance(arguments, dict) else {},
        result=None if result_row is None else result_row["result"],
        system_text="\n".join(systems.get(m.get("content_ref"), "") for m in messages if m["role"] == "system"),
        user_text="\n".join(str(m.get("content") or "") for m in messages if m["role"] == "user"),
        metrics=row["metrics"],
        written={} if choosing else output,
    )


def _with_learned(call: RecordedCall, before: Sequence[str], events: Sequence[str]) -> RecordedCall:
    new = Counter(events) - Counter(before)
    learned = []
    for event in events:
        if new[event]:
            new[event] -= 1
            learned.append(event)
    return replace(
        call,
        learned=[event for event in learned if _ACTION_PREFIX not in event.split("\n")[0]],
        events_missing_before=bool(before) and len(learned) == len(events),
    )


def _recent_events_in(user_text: str) -> list[str]:
    section = re.search(r"^【直近の出来事】\n(.*?)(?=^【|\Z)", user_text, flags=re.MULTILINE | re.DOTALL)
    if section is None:
        return []
    return _events_in(section.group(1))


def _events_in(lines: str) -> list[str]:
    return [event.strip() for event in re.split(r"^- (?=\[)", lines, flags=re.MULTILINE)[1:]]


def _without_time(event: str) -> str:
    return event.partition("] ")[2]


def _outcomes_in(path: Path) -> Mapping[str, str] | None:
    states = _states_in(path, "world_state", PersonOutcomesCodec.kind)
    try:
        mementos = [PersonOutcomesCodec().from_json(state) for state in states]
    except StoredMementoUnreadableException:
        return None
    if not mementos:
        return None
    return {entry.person.value: _outcome_text(entry.outcome) for memento in mementos for entry in memento.outcomes}


def _outcome_text(outcome: Any) -> str:
    if isinstance(outcome, Died):
        return "死亡"
    return "決着なし" if isinstance(outcome, Undecided) else outcome.value


def _learned_after_last_hand(path: Path) -> Mapping[str, Sequence[str]] | None:
    states = _states_in(path, "being_state", ShortTermMemoryCodec.kind)
    try:
        mementos = [ShortTermMemoryCodec().from_json(state) for state in states]
    except StoredMementoUnreadableException:
        return None
    if not mementos:
        return None
    learned = {}
    for memento in mementos:
        last = max((i for i, e in enumerate(memento.experiences) if isinstance(e, Attempt)), default=-1)
        learned[memento.being_id.value] = _events_in(experience_lines(memento.experiences[last + 1 :]) or "")
    return learned


def _states_in(path: Path, table: str, kind: str) -> Sequence[Any]:
    if not path.is_file():
        return []
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return [json.loads(row[0]) for row in connection.execute(f"SELECT state FROM {table} WHERE kind = ?", (kind,))]
    except sqlite3.DatabaseError:
        return []
    finally:
        connection.close()
