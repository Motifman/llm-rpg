from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, final

from ai_rpg_world.experiment.infrastructure.run_analysis import RecordedCall, RunAnalysis
from ai_rpg_world.experiment.infrastructure.run_analysis_material import texts_written

_SECTIONS = ("overview", "turning_points", "interesting", "world_to_fix", "agents_to_fix")
_TO_FIX = frozenset({"world_to_fix", "agents_to_fix"})
_REQUIRED = frozenset({"title", "confirmed", "quotes"})


@final
class WrittenAnalysisRefused(Exception):
    pass


@final
@dataclass(frozen=True, kw_only=True)
class Quote:
    call: RecordedCall
    words: str
    said_as: str


@final
@dataclass(frozen=True, kw_only=True)
class WrittenPoint:
    """``confirmed`` は記録で確かめたこと、``guess`` は推測。直したい所にだけ ``proposal`` (直し方の案) がある。"""

    title: str
    confirmed: str
    guess: str | None
    proposal: str | None
    quotes: Sequence[Quote]


@final
@dataclass(frozen=True, kw_only=True)
class WrittenAnalysis:
    overview: Sequence[WrittenPoint]
    turning_points: Sequence[WrittenPoint]
    interesting: Sequence[WrittenPoint]
    world_to_fix: Sequence[WrittenPoint]
    agents_to_fix: Sequence[WrittenPoint]


def read_written_analysis(path: Path, analysis: RunAnalysis) -> WrittenAnalysis:
    """形が違う所と、引用が記録に無い所を、全部挙げて断る。"""
    try:
        written = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise WrittenAnalysisRefused(f"{path}: {error}") from error
    if not isinstance(written, dict) or written.keys() != set(_SECTIONS):
        raise WrittenAnalysisRefused(f"{path}: 欄は {', '.join(_SECTIONS)} の 5 つ。書くことの無い欄は [] にする")
    calls = {call.anchor: call for call in analysis.calls}
    errors: list[str] = []
    sections = {name: _points(name, written[name], calls, errors) for name in _SECTIONS}
    if errors:
        raise WrittenAnalysisRefused("\n".join(errors))
    return WrittenAnalysis(**sections)


def _points(section: str, rows: Any, calls: Mapping[str, RecordedCall], errors: list[str]) -> Sequence[WrittenPoint]:
    if not isinstance(rows, list):
        errors.append(f"{section}: 並び ([]) ではない")
        return []
    points = []
    required = _REQUIRED | ({"proposal"} if section in _TO_FIX else set())
    for number, row in enumerate(rows, start=1):
        at = f"{section} の {number} つめ"
        if not isinstance(row, dict) or not required <= row.keys() <= required | {"guess"}:
            errors.append(f"{at}: 欄は {', '.join(sorted(required))} と、推測があれば guess")
            continue
        if any(not isinstance(row[name], str) or not row[name].strip() for name in row.keys() - {"quotes"}):
            errors.append(f"{at}: 文が空か、文でない")
            continue
        points.append(
            WrittenPoint(
                title=row["title"],
                confirmed=row["confirmed"],
                guess=row.get("guess"),
                proposal=row.get("proposal"),
                quotes=_quotes(at, row["quotes"], calls, errors),
            )
        )
    return points


def _quotes(at: str, rows: Any, calls: Mapping[str, RecordedCall], errors: list[str]) -> Sequence[Quote]:
    if not isinstance(rows, list) or not rows:
        errors.append(f"{at}: 元の手の引用 (quotes) が無い")
        return []
    quotes = []
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"hand", "words"}:
            errors.append(f"{at}: 引用の欄は hand と words")
            continue
        hand, words = row["hand"], row["words"]
        if not isinstance(hand, str) or not isinstance(words, str):
            errors.append(f"{at}: hand は手の番号 1 つ、words は文 1 つ")
            continue
        # 1 文字や数字だけの引用は、どの手の記録にも当たり、確かめたことにならない
        if sum(letter.isalpha() for letter in words) < 2:
            errors.append(f"{at}: 引用「{words}」は短すぎる。何のことか分かるところまで写す")
            continue
        call = calls.get(hand)
        said_as = None if call is None else _where_said(call, words)
        if call is None or said_as is None:
            errors.append(f"{at}: {hand} の記録に「{words}」は無い")
            continue
        quotes.append(Quote(call=call, words=words, said_as=said_as))
    return quotes


def _where_said(call: RecordedCall, words: str) -> str | None:
    places: Mapping[str, Sequence[str | None]] = {
        "心の声": [call.inner_thought],
        "発言": [call.speech],
        "メモ": [str(change.get("text") or "") for change in call.memo_changes],
        "選んだ行動": call.chosen_values,
        "本人に出た文": [call.told],
        "書き起こした記憶": texts_written(call),
        "読んだプロンプト": [call.user_text, call.system_text],
    }
    looked_for = _one_line(words)
    return next(
        (place for place, texts in places.items() if any(looked_for in _one_line(text or "") for text in texts)), None
    )


def _one_line(text: str) -> str:
    return " ".join(text.split())
