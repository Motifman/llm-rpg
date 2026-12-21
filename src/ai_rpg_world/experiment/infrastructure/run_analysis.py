from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any, final

from ai_rpg_world.experiment.infrastructure.choice_results import (
    DONE,
    MISFIT,
    OWN_TOOL_DONE,
    OWN_TOOL_REFUSED,
    REFUSED,
    UNOFFERED_TOOL,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CHOOSING_ACTION
from ai_rpg_world.experiment.infrastructure.recorded_end_state import (
    EndOfPerson,
    RememberedEvent,
    ends_of_people,
    events_in,
    remembered_events,
)
from ai_rpg_world.experiment.infrastructure.recorded_run import RecordedRun, read_recorded_run
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document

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
class NotableEvent:
    """``first_hand`` は、それを知って最初に選んだ手。誰も手を選ばないうちに run が終わったなら None。"""

    text: str
    people: int
    first_hand: RecordedCall | None
    world_round: int
    stands_out: bool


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
    ends: Mapping[str, EndOfPerson] | None
    remembered: Mapping[str, Sequence[RememberedEvent]]
    memories_not_read: Sequence[str]
    outcome_announcements: Mapping[str, str]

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

    def learned_after_last_hand(self, person_id: str) -> Sequence[str]:
        return [event.text for event in self.remembered.get(person_id, ()) if event.after_last_hand]

    def notable_events(self) -> Sequence[NotableEvent]:
        """世界が手を止めさせるつもりで知らせた、目立つ出来事と、人の半分以上 (2 人以上) が知ったほかの出来事。

        ほかの出来事からは、同じ文がほかにもあるものと、部屋の全員に届いて数が多い発言を除く。run の終わりの短期記憶に
        残っていない古い出来事は、知らせの種類が分からないので、そのうち全員が知ったものを目立つ出来事とする。
        """
        learners: dict[str, set[str]] = defaultdict(set)
        first_hands: dict[str, RecordedCall] = {}
        for hand in self.hands:
            for event in hand.learned:
                learners[event].add(hand.person_id)
                first_hands.setdefault(event, hand)
        for person_id in self.remembered:
            for event in self.learned_after_last_hand(person_id):
                learners[event].add(person_id)
        same_text = Counter(_without_time(event) for event in learners)
        speeches = {hand.speech for hand in self.hands if hand.speech}
        stands_out = {event.text: event.stands_out for events in self.remembered.values() for event in events}
        rounds = self._rounds_by_time()
        notable = [
            NotableEvent(
                text=event,
                people=len(people),
                first_hand=(first := first_hands.get(event)),
                world_round=rounds.get(_time_of(event), self.rounds if first is None else first.world_round),
                stands_out=stands_out.get(event, len(people) == len(self.names)),
            )
            for event, people in learners.items()
            if stands_out.get(event)
            or (
                len(people) >= max(2, len(self.names) / 2)
                and same_text[_without_time(event)] == 1
                and not any(speech in event for speech in speeches)
            )
        ]
        return sorted(notable, key=lambda event: event.world_round)

    def _rounds_by_time(self) -> Mapping[str, int]:
        rounds: dict[str, int] = {}
        for hand in self.hands:
            if now := re.search(r"^現在時刻: (.+)$", hand.user_text, flags=re.MULTILINE):
                rounds.setdefault(now.group(1), hand.world_round)
        for events in self.remembered.values():
            for event in events:
                if event.world_round is not None:
                    rounds.setdefault(_time_of(event.text), event.world_round)
        return rounds

    def end_text(self, person_id: str) -> str | None:
        """シナリオが、その結末になった人に知らせる文。結末が無いか、文が記録に無ければ None。"""
        end = (self.ends or {}).get(person_id)
        text = None if end is None or end.outcome_id is None else self.outcome_announcements.get(end.outcome_id)
        return None if text is None else text.replace("{each_person}", self.names.get(person_id, person_id))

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
        "モデル": (settings.get("llm_values") or {}).get("LLM_MODEL") or settings.get("llm_client") or "記録なし",
        "シナリオの hash": str(conditions.get("scenario_sha256") or "記録なし")[:12],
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
    memories = [remembered_events(run.run_dir / "beings.sqlite") for run in runs]
    return RunAnalysis(
        runs=runs,
        earlier_run_not_found=not_found,
        hands=hands,
        writings=writings,
        ends=ends_of_people(runs[-1].run_dir / "world.sqlite"),
        remembered=_remembered_in(memories),
        memories_not_read=[run.run_dir.name for run, memory in zip(runs, memories, strict=True) if memory is None],
        outcome_announcements=_outcome_announcements(runs[-1]),
    )


def _remembered_in(
    memories: Sequence[Mapping[str, Sequence[RememberedEvent]] | None],
) -> Mapping[str, Sequence[RememberedEvent]]:
    """最後の run の記憶に、前の run の終わりにはまだ残っていた、古い出来事を足す。"""
    *earlier, last = [memory or {} for memory in memories]
    remembered: dict[str, list[RememberedEvent]] = defaultdict(list)
    for run in earlier:
        for person_id, events in run.items():
            remembered[person_id].extend(replace(event, after_last_hand=False) for event in events)
    for person_id, events in last.items():
        remembered[person_id].extend(events)
    return remembered


def _outcome_announcements(run: RecordedRun) -> Mapping[str, str]:
    scenario = _scenario_of(run)
    outcomes = scenario.get("outcomes")
    if not isinstance(outcomes, dict):
        return {}
    return {
        str(outcome_id): str(declared["announcement"])
        for outcome_id, declared in outcomes.items()
        if isinstance(declared, dict) and "announcement" in declared
    }


def _scenario_of(run: RecordedRun) -> Mapping[str, Any]:
    path = run.run_dir / Path((run.conditions or {}).get("scenario_path") or "").name
    if path.suffix != ".yaml" or not path.is_file():
        return {}
    value = read_yaml_document(path.read_text(encoding="utf-8")).value
    return value if isinstance(value, dict) else {}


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
    return events_in(section.group(1))


def _without_time(event: str) -> str:
    return event.partition("] ")[2]


def _time_of(event: str) -> str:
    return event[1:].partition("]")[0]
