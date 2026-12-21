from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from ai_rpg_world.experiment.infrastructure.run_analysis import (
    PERFORMED,
    TURNED_DOWN,
    RecordedCall,
    RunAnalysis,
    conditions_of,
)

_NO_RESULT = "結果の記録なし"


def material_of(analysis: RunAnalysis) -> str:
    """run を通読するための文。手と書き起こしには引用に使う番号が付き、何度も出る出来事は 2 度目から番号だけで出る。"""
    numbers: dict[str, str] = {}
    return "\n".join(
        [
            *_conditions(analysis),
            *_notable(analysis),
            *_turned_down(analysis),
            *_hands(analysis, numbers),
            *_ends(analysis, numbers),
            *_writings(analysis),
            "",
        ]
    )


def _conditions(analysis: RunAnalysis) -> list[str]:
    ending: Mapping[str, Any] = analysis.last_run.ending or {}
    performed, turned_down = analysis.share_of(PERFORMED), analysis.share_of(TURNED_DOWN)
    results = (
        f"行えた手: {performed.count} / {performed.total}、断られた手と選び間違い: {turned_down.count} / {turned_down.total}"
        if performed.total
        else "手がどうなったかの記録は無い"
    )
    return [
        "# run",
        *(f"{name}: {value}" for name, value in conditions_of(analysis).items()),
        f"終わり方: {ending.get('outcome', '記録なし')}、回った巡り: {analysis.rounds}",
        f"手の数: {len(analysis.hands)}、結果の記録がある手: {len(analysis.hands_with_result)}",
        results,
    ]


def _ends(analysis: RunAnalysis, numbers: dict[str, str]) -> list[str]:
    lines = ["", "# 人の終わり"]
    for person, name in analysis.names.items():
        end = (analysis.ends or {}).get(person)
        rounds = "" if end is None else end.died_in_round or end.left_in_round or ""
        count = sum(hand.person_id == person for hand in analysis.hands)
        lines.append(
            f"{name}: {'記録なし' if end is None else end.fate.value}{f' ({rounds} 巡り目)' if rounds else ''}、{count} 手"
        )
        known, new = _split(analysis.learned_after_last_hand(person), numbers)
        lines.extend([f"  最後の手のあとに知った、ほかの手にも出た出来事: {known}"] if known else [])
        lines.extend(new)
    return lines


def _notable(analysis: RunAnalysis) -> list[str]:
    return [
        "",
        "# 目立つ出来事",
        *(
            f"{event.world_round} 巡り目 {event.people} / {len(analysis.names)} 人: {event.text}"
            for event in analysis.notable_events()
            if event.stands_out
        ),
    ]


def _turned_down(analysis: RunAnalysis) -> list[str]:
    total = len(analysis.hands_with_result)
    lines = ["", "# 断られた手と選び間違い (同じ文ごと)"]
    if not total:
        return [*lines, "記録に無い"]
    for group in analysis.turned_down_groups():
        hands = " ".join(f"{hand.anchor}({hand.name})" for hand in group.hands)
        lines.append(
            f"{len(group.hands)} / {total} 手 {group.outcome} {group.reason_code or ''}: {group.told}\n  {hands}"
        )
    return lines


def _hands(analysis: RunAnalysis, numbers: dict[str, str]) -> list[str]:
    by_round: dict[int, list[RecordedCall]] = defaultdict(list)
    for hand in analysis.hands:
        by_round[hand.world_round].append(hand)
    lines = ["", "# すべての手"]
    for world_round, hands in sorted(by_round.items()):
        lines.extend(["", f"## {world_round} 巡り目"])
        for hand in hands:
            lines.extend(_hand(hand, numbers))
    return lines


def _hand(hand: RecordedCall, numbers: dict[str, str]) -> list[str]:
    known, new = _split(hand.learned, numbers)
    chosen = " / ".join(hand.chosen_values)
    outcome = _NO_RESULT if hand.result is None else hand.outcome
    titled = {
        "ほかの手にも出た出来事": known,
        "心の声": hand.inner_thought,
        "発言": hand.speech,
        "メモ": "、".join(
            f"{change.get('do')} {change.get('text') or change.get('id') or ''}" for change in hand.memo_changes
        ),
        "本人に出た文": hand.told,
    }
    gap = (
        ["  (前の手から出来事がつながらない。あいだの出来事は出ていないことがある)"]
        if hand.events_missing_before
        else []
    )
    return [
        f"[{hand.anchor}] {hand.name} {hand.tool or '道具を選ばなかった'} {chosen} → {outcome}",
        *gap,
        *new,
        *(f"  {title}: {text}" for title, text in titled.items() if text),
    ]


def _split(events: Sequence[str], numbers: dict[str, str]) -> tuple[str, list[str]]:
    known, new = [], []
    for event in events:
        if event in numbers:
            known.append(numbers[event])
            continue
        numbers[event] = f"E{len(numbers) + 1}"
        new.append(f"  {numbers[event]} {event}")
    return " ".join(known), new


def _writings(analysis: RunAnalysis) -> list[str]:
    lines = ["", "# 書き起こした記憶"]
    for call in analysis.writings:
        texts = "\n  ".join(texts_written(call)) or "(書けなかった)"
        lines.append(f"[{call.anchor}] {call.world_round} 巡り目 {call.name} {call.phase}\n  {texts}")
    return [*lines, *_forgotten(analysis)]


def _forgotten(analysis: RunAnalysis) -> list[str]:
    title = "いきさつ無しで古い出来事を忘れたこと"
    forgotten = analysis.forgotten_without_backstory
    if not forgotten:
        return [f"{title}: {'記録に無い' if forgotten is None else '0 回'}"]
    return [f"{title}:", *(f"  {analysis.names.get(one.person_id, one.person_id)}: {one.text}" for one in forgotten)]


def texts_written(call: RecordedCall) -> list[str]:
    return [text for value in call.written.values() for text in _strings_in(value)]


def _strings_in(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for inner in value.values() for text in _strings_in(inner)]
    if isinstance(value, list):
        return [text for inner in value for text in _strings_in(inner)]
    return []
