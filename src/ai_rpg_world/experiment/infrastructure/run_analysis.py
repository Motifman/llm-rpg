from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any, final

from ai_rpg_world.experiment.infrastructure.choice_results import (
    CUT_OFF_AND_RESENT,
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
    with_who_left_early,
)
from ai_rpg_world.experiment.infrastructure.recorded_occurrences import occurrences_in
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
    tokens: Mapping[str, int]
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
    def said(self) -> Sequence[str]:
        """行動に添えて言えた一言が、本人の【直近の出来事】に入った文。前の run には記録が無い。"""
        return [] if self.result is None else self.result.get("said") or []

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
    """``first_hand`` は、それを知って最初に選んだ手。誰も手を選ばないうちに run が終わったなら None。

    ``tellings`` は、人ごとに違った文と、その文を受け取った人。1 通りだけなら空。
    """

    text: str
    people: int
    first_hand: RecordedCall | None
    world_round: int
    stands_out: bool
    tellings: Mapping[str, Sequence[str]] = field(default_factory=dict)


@final
@dataclass(frozen=True, kw_only=True)
class ForgottenRange:
    """``until_round`` は忘れた最後の出来事の巡り、``in_round`` は忘れた巡り。どちらも 1 から数える。"""

    person_id: str
    experience_count: int
    until_round: int | None
    in_round: int | None
    backstory_came_later: bool

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> ForgottenRange:
        until, at = row["until_world_tick"], row["at_world_tick"]
        return cls(
            person_id=row["person"],
            experience_count=row["experience_count"],
            until_round=None if until is None else until + 1,
            in_round=None if at is None else at + 1,
            backstory_came_later=row["backstory_came_later"],
        )

    @property
    def text(self) -> str:
        until = "" if self.until_round is None else f"{self.until_round} 巡り目までの"
        unknown = " (どの巡りまでかは記録なし)" if self.until_round is None else ""
        at = "" if self.in_round is None else f"{self.in_round} 巡り目に、"
        later = "。いきさつは、忘れたあとに書けた" if self.backstory_came_later else ""
        return f"{at}{until}出来事 {self.experience_count} 件を忘れた{unknown}{later}"


@final
@dataclass(frozen=True, kw_only=True)
class CallCosts:
    calls: int
    calls_with_cost: int
    cost_usd: float


@final
@dataclass(frozen=True, kw_only=True)
class TokenShare:
    part: int
    whole: int
    calls_with_tokens: Share


@final
@dataclass(frozen=True, kw_only=True)
class RunAnalysis:
    """run 1 本の数。止めて再開した run は、``runs`` に古い順で並べ、つなげて数える。

    ``cut_off`` は、考えの途中で切れて送り直した呼び出し。送り直した方だけを手と数える。
    """

    runs: Sequence[RecordedRun]
    earlier_run_not_found: str | None
    hands: Sequence[RecordedCall]
    cut_off: Sequence[RecordedCall]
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
        return [*self.choosing_calls, *self.writings]

    @property
    def choosing_calls(self) -> Sequence[RecordedCall]:
        return [*self.hands, *self.cut_off]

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

    @property
    def forgotten_without_backstory(self) -> Sequence[ForgottenRange] | None:
        """いきさつが無いまま忘れた範囲。止めて再開したどれかの run に記録が無ければ None。"""
        rows = [(run.ending or {}).get("forgotten_without_backstory") for run in self.runs]
        known = [run_rows for run_rows in rows if run_rows is not None]
        if len(known) < len(rows):
            return None
        return [ForgottenRange.from_row(row) for run_rows in known for row in run_rows]

    def learned_after_last_hand(self, person_id: str) -> Sequence[str]:
        return [event.text for event in self.remembered.get(person_id, ()) if event.after_last_hand]

    @property
    def origins_recorded(self) -> bool:
        return all(run.observations is not None for run in self.runs)

    def notable_events(self) -> Sequence[NotableEvent]:
        return self._notable_by_origin() if self.origins_recorded else self._notable_by_text()

    def _notable_by_origin(self) -> Sequence[NotableEvent]:
        """世界か作者が目立つとした出来事と、人の半分以上 (2 人以上) が知ったほかの出来事。発言は除く。"""
        first_hands: dict[tuple[str, str], int] = {}
        for at, hand in enumerate(self.hands):
            for event in hand.learned:
                first_hands.setdefault((hand.person_id, event), at)
        told = [one for run in self.runs for row in run.observations or () for one in occurrences_in(row)]
        same_text = Counter(_without_time(one.text) for one in told)
        notable = []
        for one in told:
            if one.is_speech or (
                not one.stands_out
                and (len(one.people) < max(2, len(self.names) / 2) or same_text[_without_time(one.text)] > 1)
            ):
                continue
            known = [
                first_hands[person, text]
                for text, people in one.people_by_text.items()
                for person in people
                if (person, text) in first_hands
            ]
            notable.append(
                NotableEvent(
                    text=one.text,
                    people=len(one.people),
                    first_hand=self.hands[min(known)] if known else None,
                    world_round=one.world_round,
                    stands_out=one.stands_out,
                    tellings={
                        text: [self.names.get(person, person) for person in sorted(people)]
                        for text, people in one.people_by_text.items()
                    }
                    if len(one.people_by_text) > 1
                    else {},
                )
            )
        return notable

    def _notable_by_text(self) -> Sequence[NotableEvent]:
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

    def calls_without_choice(self) -> Counter[str]:
        return Counter(
            str(call.metrics.get("error_code") or "理由の記録なし") for call in self.choosing_calls if not call.tool
        )

    def token_share(self, part: str, whole: str) -> TokenShare:
        """両方の数が記録にある呼び出しだけで比べる。返ってこなかった数を 0 と混ぜない。"""
        known = [
            (call.tokens[part], call.tokens[whole])
            for call in self.calls
            if part in call.tokens and whole in call.tokens
        ]
        return TokenShare(
            part=sum(tokens for tokens, _ in known),
            whole=sum(tokens for _, tokens in known),
            calls_with_tokens=Share(count=len(known), total=len(self.calls)),
        )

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
    cut_off: list[RecordedCall] = []
    writings: list[RecordedCall] = []
    seen_events: dict[str, list[str]] = {}
    said_since: dict[str, Sequence[str]] = {}
    for run in runs:
        system_texts = {row["system_prompt_id"]: row["content"] for row in run.system_prompts or ()}
        resent = _cut_off_and_resent(run)
        for row in run.calls or ():
            if row["phase"] != CHOOSING_ACTION:
                writings.append(_call_of(run, row, system_texts, f"kaki{len(writings) + 1}"))
                continue
            if row["llm_call_id"] in resent:
                cut_off.append(_call_of(run, row, system_texts, f"kire{len(cut_off) + 1}"))
                continue
            call = _call_of(run, row, system_texts, f"te{len(hands) + 1}")
            events = _recent_events_in(call.user_text)
            before = seen_events.get(call.person_id, [])
            seen_events[call.person_id] = events
            hands.append(_with_learned(call, before, events, said_since.get(call.person_id, ())))
            said_since[call.person_id] = call.said
    memories = [remembered_events(run.run_dir / "beings.sqlite") for run in runs]
    remembered = _remembered_in(memories)
    ends = ends_of_people(runs[-1].run_dir / "world.sqlite")
    return RunAnalysis(
        runs=runs,
        earlier_run_not_found=not_found,
        hands=hands,
        cut_off=cut_off,
        writings=writings,
        ends=None if ends is None else with_who_left_early(ends, [run.ending or {} for run in runs], remembered),
        remembered=remembered,
        memories_not_read=[run.run_dir.name for run, memory in zip(runs, memories, strict=True) if memory is None],
        outcome_announcements=_outcome_announcements(runs[-1]),
    )


def _cut_off_and_resent(run: RecordedRun) -> frozenset[str]:
    resent = {row["llm_call_id"] for row in run.choice_results or () if row["result"]["outcome"] == CUT_OFF_AND_RESENT}
    by_turn: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for call in run.choosing_calls:
        by_turn[call["being_id"], call["world_tick"]].append(call)
    # 結果の記録が無い run では、道具を選ばずに終わり、同じ巡りに同じ人がもう 1 度呼んだものを、送り直しとみる
    resent |= {
        before["llm_call_id"]
        for calls in by_turn.values()
        for before, _ in pairwise(calls)
        if run.result_row_of(before) is None and not _tool_of(before)
    }
    return frozenset(resent)


def _tool_of(row: Mapping[str, Any]) -> str | None:
    output = row["output"] if isinstance(row["output"], dict) else {}
    return output.get("name") or output.get("tool")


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
        read = {run.run_dir.resolve() for run in runs}
        candidates = [
            path
            for path in (Path(earlier), runs[0].run_dir.parent / Path(earlier).name)
            if path.is_dir() and path.resolve() not in read
        ]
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
        tool=_tool_of(row) if choosing else None,
        arguments=arguments if isinstance(arguments, dict) else {},
        result=None if result_row is None else result_row["result"],
        system_text="\n".join(systems.get(m.get("content_ref"), "") for m in messages if m["role"] == "system"),
        user_text="\n".join(str(m.get("content") or "") for m in messages if m["role"] == "user"),
        metrics=row["metrics"],
        tokens=_tokens_returned(row),
        written={} if choosing else output,
    )


def _tokens_returned(row: Mapping[str, Any]) -> Mapping[str, int]:
    """接続先の返事にあった数だけ。記録の ``metrics`` は、返ってこなかった数も 0 と書くので使わない。"""
    raw = (row.get("response") or {}).get("raw")
    usage = raw.get("usage") if isinstance(raw, dict) else None
    if not isinstance(usage, dict):
        return {}
    prompt_details = usage.get("prompt_tokens_details") or {}
    completion_details = usage.get("completion_tokens_details") or {}
    cached = (
        prompt_details.get("cached_tokens"),
        usage.get("cache_read_input_tokens"),
        usage.get("cached_tokens"),
    )
    returned = {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "cached_tokens": next((count for count in cached if count is not None), None),
        "reasoning_tokens": completion_details.get("reasoning_tokens"),
    }
    return {name: count for name, count in returned.items() if count is not None}


def _with_learned(
    call: RecordedCall, before: Sequence[str], events: Sequence[str], said: Sequence[str]
) -> RecordedCall:
    new = Counter(events) - Counter(before)
    learned = []
    for event in events:
        if new[event]:
            new[event] -= 1
            learned.append(event)
    own_words = Counter(said)
    known = []
    for event in learned:
        if own_words[_without_time(event)]:
            own_words[_without_time(event)] -= 1
        elif _ACTION_PREFIX not in event.split("\n")[0]:
            known.append(event)
    return replace(
        call,
        learned=known,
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
