from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from html import escape
from typing import Any

from ai_rpg_world.experiment.infrastructure.choice_results import (
    CALL_FAILED,
    DONE,
    MISFIT,
    NO_TOOL_CALL,
    NOT_SENT_TO_WORLD,
    OWN_TOOL_DONE,
    OWN_TOOL_REFUSED,
    REFUSED,
    UNOFFERED_TOOL,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import WRITING_BACKSTORY, WRITING_EPISODES
from ai_rpg_world.experiment.infrastructure.run_analysis import (
    PERFORMED,
    TURNED_DOWN,
    CallCosts,
    NotableEvent,
    RecordedCall,
    RunAnalysis,
    Share,
    TokenShare,
    conditions_of,
    costs_of,
)
from ai_rpg_world.experiment.infrastructure.run_analysis_page_assets import SCRIPT, STYLE
from ai_rpg_world.experiment.infrastructure.written_analysis import WrittenAnalysis, WrittenPoint

_NO_RESULTS = "この run には記録が無い"
_CONTENT_POLICY = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"

_OUTCOMES = {
    DONE: "行えた",
    OWN_TOOL_DONE: "行えた (自分の記憶の操作)",
    REFUSED: "断られた",
    OWN_TOOL_REFUSED: "断られた (自分の記憶の操作)",
    MISFIT: "選び間違い",
    UNOFFERED_TOOL: "出していない道具を選んだ",
    NO_TOOL_CALL: "道具を選ばなかった",
    CALL_FAILED: "呼び出しが落ちた",
    NOT_SENT_TO_WORLD: "世界に渡さなかった",
}
_ENDINGS = {
    "ROUND_LIMIT_REACHED": "巡りの上限まで回った",
    "WORLD_ENDED": "世界が終わった",
    "ERROR": "途中で落ちた",
}
_PHASES = {WRITING_EPISODES: "エピソード", WRITING_BACKSTORY: "いきさつ"}
_MEMO_CHANGES = {"add": "書いた", "edit": "書き直した", "remove": "消した"}

_TOOL_MARKS = {
    "travel_to": ("移", "移動する"),
    "set_sub_location": ("区", "場所の中の区画を移る"),
    "explore": ("探", "辺りを探る"),
    "interact": ("操", "物を操作する"),
    "wait": ("待", "待つ"),
    "speak": ("話", "話す"),
    "introduce_self": ("名", "名乗る"),
    "use_item": ("使", "品物を使う"),
    "drop_item": ("置", "品物を置く"),
    "pickup_item": ("拾", "品物を拾う"),
    "give_item": ("渡", "品物を渡す"),
    "tend_to_player": ("介", "介抱する"),
    "vote": ("票", "投票する"),
    "hold_item": ("持", "手に持つ"),
    "put_away_item": ("収", "手の物をしまう"),
    "episode_recall": ("思", "思い出す"),
    "episode_revise_index": ("目", "思い出の目次を直す"),
}


def page_of(analysis: RunAnalysis, compared: RunAnalysis | None = None, written: WrittenAnalysis | None = None) -> str:
    title = f"run の分析: {analysis.last_run.run_id}"
    body = [
        f"<h1>{escape(title)}</h1>",
        _written_card("どんな run だったか", None if written is None else written.overview),
        *_overview(analysis),
        *_flow(analysis),
        _written_card("転機", None if written is None else written.turning_points),
        '<h2 id="midokoro">面白かった所と直したい所</h2>',
        _written_card("面白かった所", None if written is None else written.interesting),
        *(
            [_written_card("直したい所", None)]
            if written is None
            else [
                _written_card("直したい所: 世界の側", written.world_to_fix),
                _written_card("直したい所: エージェントの側", written.agents_to_fix),
            ]
        ),
        '<h2 id="suji">詳しい数字</h2>',
        '<h3 id="joken">run の条件</h3>',
        f'<div class="card">{_facts({**conditions_of(analysis), "手の数": _hand_count(analysis)})}</div>',
        *_people(analysis),
        *_memory(analysis),
        *_turned_down(analysis),
        *_efficiency(analysis),
        *([] if compared is None else _comparison(analysis, compared)),
        *_record_gaps(analysis),
        *_all_hands(analysis),
    ]
    links = [("top", "概要"), ("nagare", "流れ"), ("midokoro", "見どころ"), ("suji", "数字"), ("te", "すべての手")]
    return "".join(
        [
            '<!doctype html><html lang="ja"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            f'<meta http-equiv="Content-Security-Policy" content="{_CONTENT_POLICY}">',
            f"<title>{escape(title)}</title><style>{STYLE}</style></head>",
            '<body id="top"><nav>',
            *(f'<a href="#{anchor}">{text}</a>' for anchor, text in links),
            "</nav><main>",
            *body,
            f'</main><script type="application/json" id="prompts">{_prompts_json(analysis.calls)}</script>',
            f"<script>{SCRIPT}</script></body></html>",
        ]
    )


def _prompts_json(calls: Sequence[RecordedCall]) -> str:
    """プロンプトは同じ行の繰り返しが大半なので、行を 1 度だけ持ち、番号で並べる。"""
    numbers: dict[str, int] = {}

    def numbered(text: str) -> list[int]:
        return [numbers.setdefault(line, len(numbers)) for line in text.split("\n")]

    texts = {f"{call.anchor}-system": numbered(call.system_text) for call in calls}
    texts.update({f"{call.anchor}-user": numbered(call.user_text) for call in calls})
    return json.dumps({"lines": list(numbers), "texts": texts}, ensure_ascii=False).replace("<", "\\u003c")


def _overview(analysis: RunAnalysis) -> list[str]:
    conditions = conditions_of(analysis)
    facts = {"シナリオ": conditions["シナリオ"], "モデル": conditions["モデル"], **_headline(analysis)}
    notes = []
    if len(analysis.runs) > 1:
        names = " → ".join(run.run_dir.name for run in analysis.runs)
        notes.append(f"止めて再開した run をつなげて数えた: {names}")
    if analysis.earlier_run_not_found is not None:
        notes.append(f"続きの元の run ({analysis.earlier_run_not_found}) が手元に無く、その分は入っていない")
    elif analysis.hands and analysis.hands[0].world_round > 1:
        notes.append(f"{analysis.hands[0].world_round - 1} 巡り目までの手は、この記録に入っていない")
    return [
        f'<div class="card">{_facts(facts)}</div>',
        *(f'<p class="note lack">{escape(note)}</p>' for note in notes),
    ]


def _headline(analysis: RunAnalysis) -> Mapping[str, str]:
    elapsed = analysis.elapsed_sec
    has_results = bool(analysis.hands_with_result)
    return {
        "回った巡り": f"{analysis.rounds} 巡り",
        "終わり方": _ending_text(analysis),
        "費用": _cost(costs_of(analysis.calls)),
        "かかった時間": "記録なし" if elapsed is None else f"{elapsed / 60:.1f} 分",
        "行えた手": _share(analysis.share_of(PERFORMED)) if has_results else _NO_RESULTS,
        "断られた手と選び間違い": _share(analysis.share_of(TURNED_DOWN)) if has_results else _NO_RESULTS,
    }


def _hand_count(analysis: RunAnalysis) -> str:
    return f"{len(analysis.hands)} 手 ({len(analysis.names)} 人)"


def _flow(analysis: RunAnalysis) -> list[str]:
    people = analysis.names
    cells: dict[tuple[int, str], list[str]] = defaultdict(list)
    for hand in analysis.hands:
        cells[hand.world_round, hand.person_id].append(_cell(hand))
    deaths = {
        person: end.died_in_round for person, end in (analysis.ends or {}).items() if end.died_in_round is not None
    }
    for person, world_round in deaths.items():
        cells[world_round, person].append('<b class="died" title="死亡">†</b>')
    decided = {
        person: end.left_in_round for person, end in (analysis.ends or {}).items() if end.left_in_round is not None
    }
    for person, world_round in decided.items():
        cells[world_round, person].append('<b title="結末が決まった">◆</b>')
    events = analysis.notable_events()
    outstanding = [event for event in events if event.stands_out]
    first_in_round = {event.world_round: at for at, event in reversed(list(enumerate(outstanding, start=1)))}
    rows = [
        _round_row(world_round, first_in_round.get(world_round), [cells[world_round, person] for person in people])
        for world_round in sorted(
            {hand.world_round for hand in analysis.hands} | {*deaths.values()} | {*decided.values()} | {*first_in_round}
        )
    ]
    if analysis.ends is not None:
        fates = "".join(f"<td>{_fate(analysis, person)}</td>" for person in people)
        rows.append(f'<tr><th scope="row">終</th>{fates}</tr>')
    used = Counter(hand.tool for hand in analysis.hands if hand.tool)
    marks = [f"<span><b>{escape(_mark(tool))}</b> {escape(_tool_name(tool))}</span>" for tool in used]
    return [
        '<h2 id="nagare">出来事の流れ</h2>',
        '<p class="note">縦が巡り、横が人。押すとその手が開く。<b class="star">★</b> は目立つ出来事のあった巡りで、押すと下の出来事へ'
        "飛ぶ。† は死亡、◆ は生きて結末が決まったこと。青い地は声を出した手、赤い枠と × は断られた手と選び間違い、点線の – は道具を選ばずに終わった呼び出し。"
        "空いた所は手番が無かった。</p>",
        f'<div class="legend">{"".join(marks)}</div>',
        '<div class="card"><table class="flow"><thead><tr><th scope="col">巡り</th>',
        *(f'<th scope="col">{escape(name)}</th>' for name in people.values()),
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>",
        *_notable(analysis, outstanding, [event for event in events if not event.stands_out]),
    ]


def _round_row(world_round: int, event_number: int | None, cells: Sequence[Sequence[str]]) -> str:
    label = f"{world_round} 巡り目の目立つ出来事"
    star = (
        ""
        if event_number is None
        else f'<a class="star" href="#dekigoto{event_number}" title="{label}" aria-label="{label}">★</a>'
    )
    row = "".join(f"<td>{''.join(cell)}</td>" for cell in cells)
    return f'<tr><th scope="row">{world_round}{star}</th>{row}</tr>'


def _fate(analysis: RunAnalysis, person: str) -> str:
    end = (analysis.ends or {}).get(person)
    if end is None:
        return "記録なし"
    return end.fate.value + ("" if end.left_in_round is None else f" ({end.left_in_round} 巡り目)")


def _notable(analysis: RunAnalysis, outstanding: Sequence[NotableEvent], others: Sequence[NotableEvent]) -> list[str]:
    rows = "".join(_event_row(analysis, event, f"dekigoto{at}") for at, event in enumerate(outstanding, start=1))
    other_rows = "".join(_event_row(analysis, event, None) for event in others)
    return [
        "<h3>目立つ出来事</h3>",
        '<p class="note">世界かシナリオが目立つとした出来事。発言と人の動作は、流れの表にその人の手として出ているので除く。'
        "人ごとに文が違う出来事は 1 つにまとめた。</p>"
        if analysis.origins_recorded
        else '<p class="note">世界が手を止めさせるつもりで知らせた出来事。音や光景で届いたものは入っていない。'
        "どの文が同じ出来事から出たかの記録が無い run なので、人ごとに文が違う出来事をまとめていない。"
        "知らせの種類が記録に残っていない古い出来事は、全員が知ったものだけを並べた。</p>",
        f'<div class="card"><table class="events"><tbody>{rows}</tbody></table></div>'
        if rows
        else "<p>無い (0 件)</p>",
        f"<details><summary>人の半分以上が知った、ほかの出来事: {len(others)} 件</summary>"
        f'<p class="note">発言と、同じ文がほかにもある出来事は除く。</p><table class="events"><tbody>{other_rows}</tbody></table></details>'
        if others
        else "",
    ]


def _event_row(analysis: RunAnalysis, event: NotableEvent, anchor: str | None) -> str:
    hand = "" if event.first_hand is None else f"、知って最初の手: {_link(event.first_hand)}"
    row = "<tr>" if anchor is None else f'<tr id="{anchor}">'
    return (
        f"{row}<td>{event.world_round} 巡り目</td>"
        f'<td>{escape(event.text)}<p class="note">{event.people} / {len(analysis.names)} 人{hand}</p>{_tellings(event)}</td></tr>'
    )


def _tellings(event: NotableEvent) -> str:
    if not event.tellings:
        return ""
    told = "".join(
        f"<tr><td>{escape('、'.join(names))}</td><td>{escape(text)}</td></tr>" for text, names in event.tellings.items()
    )
    return f"<details><summary>人ごとの文: {len(event.tellings)} 通り</summary><table><tbody>{told}</tbody></table></details>"


def _cell(hand: RecordedCall) -> str:
    down = hand.outcome in TURNED_DOWN
    mark = _mark(hand.tool) if hand.tool else "–"
    kind = "down" if down else "none" if hand.tool is None else "spoke" if hand.speech else ""
    label = f"{hand.world_round} 巡り目 {hand.name}: {_tool_name(hand.tool)}、{_outcome_label(hand)}"
    return (
        f'<a class="{kind}" href="#{hand.anchor}" title="{escape(label)}" aria-label="{escape(label)}">'
        f"{escape(mark)}{'×' if down else ''}</a>"
    )


def _people(analysis: RunAnalysis) -> list[str]:
    parts = ['<h3 id="hito">人ごと</h3>']
    for person, name in analysis.names.items():
        hands = [hand for hand in analysis.hands if hand.person_id == person]
        known = [hand for hand in hands if hand.result is not None]
        tools = Counter(_tool_name(hand.tool) for hand in hands)
        written = [call for call in analysis.writings if call.person_id == person]
        facts = {
            "手の数": _share(Share(count=len(hands), total=len(analysis.hands))),
            "断られた手と選び間違い": _share(
                Share(count=sum(hand.outcome in TURNED_DOWN for hand in known), total=len(known))
            )
            if known
            else _NO_RESULTS,
            "声を出した手": _share(Share(count=sum(bool(hand.speech) for hand in hands), total=len(hands))),
            "書き起こし": f"{len(written)} 回",
            "終わり": _fate(analysis, person),
            "結末の文": _end_text(analysis, person),
        }
        bars = "".join(
            f'<tr><td>{escape(tool)}<span class="bar" style="width:{100 * count / len(hands):.0f}%"></span></td>'
            f"<td>{_share(Share(count=count, total=len(hands)))}</td></tr>"
            for tool, count in tools.most_common()
        )
        last = "\n".join(f"- {event}" for event in analysis.learned_after_last_hand(person))
        parts.append(
            f"<details><summary><b>{escape(name)}</b> {len(hands)} 手、終わり: {escape(facts['終わり'])}"
            + (f'<span class="say">{escape(end_text)}</span>' if (end_text := analysis.end_text(person)) else "")
            + "</summary>"
            f"{_facts(facts)}<table><thead><tr><th>選んだ行動</th><th>回数</th></tr></thead><tbody>{bars}</tbody></table>"
            + (f'<h3>最後の手のあとに知ったこと</h3><div class="text">{escape(last)}</div>' if last else "")
            + "</details>"
        )
    return parts


def _end_text(analysis: RunAnalysis, person: str) -> str:
    end = (analysis.ends or {}).get(person)
    if end is None or end.outcome_id is None:
        return "無い"
    return analysis.end_text(person) or f"記録に無い (シナリオの中だけの名前: {end.outcome_id})"


def _memory(analysis: RunAnalysis) -> list[str]:
    parts = ['<h3 id="kioku">記憶</h3>']
    if not analysis.writings:
        parts.append("<p>書き起こしの記録は無い (0 回)</p>")
    for name in dict.fromkeys(call.name for call in analysis.writings):
        written = [call for call in analysis.writings if call.name == name]
        parts.append(
            f"<details><summary><b>{escape(name)}</b> が書き起こした記憶: "
            f"{_share(Share(count=len(written), total=len(analysis.writings)), '回')}</summary>"
            f"{''.join(map(_writing, written))}</details>"
        )
    parts.extend(_forgotten(analysis))
    changes = [(hand, change) for hand in analysis.hands for change in hand.memo_changes]
    hands = len({hand.anchor for hand, _ in changes})
    rows = "".join(
        f"<tr><td>{_link(hand)}</td><td>{escape(_MEMO_CHANGES.get(str(change.get('do')), str(change.get('do'))))}: "
        f"{escape(str(change.get('text') or change.get('id') or ''))}</td></tr>"
        for hand, change in changes
    )
    parts.append(
        f"<details><summary>メモを変えようとした手: {_share(Share(count=hands, total=len(analysis.hands)))}</summary>"
        '<p class="note">本人が頼んだ操作。書けたかどうかは、次のプロンプトの【メモ】で分かる。</p>'
        f"<table><tbody>{rows}</tbody></table></details>"
    )
    return parts


def _forgotten(analysis: RunAnalysis) -> list[str]:
    forgotten = analysis.forgotten_without_backstory
    if forgotten is None:
        return ['<p class="note lack">いきさつ無しで古い出来事を忘れたかは、run の終わりに数えていない</p>']
    if not forgotten:
        return ["<p>いきさつ無しで古い出来事を忘れたこと: 0 回</p>"]
    lost = sum(not one.backstory_came_later for one in forgotten)
    rows = "".join(
        f"<tr><td>{escape(analysis.names.get(one.person_id, one.person_id))}</td><td>{escape(one.text)}</td></tr>"
        for one in forgotten
    )
    late = f" (ほかに、いきさつがあとから書けたもの {len(forgotten) - lost} 回)" if lost < len(forgotten) else ""
    return [
        f"<details><summary>いきさつ無しで古い出来事を忘れたこと: {lost} 回{late}</summary>"
        '<p class="note">いきさつの書き起こしが届かないまま、短期記憶が上限に届いた。忘れた出来事は、それからの【直近の出来事】にもいきさつにも出ない。エピソードに書けたものは、思い出せることがある。</p>'
        f"<table><tbody>{rows}</tbody></table></details>"
    ]


def _writing(call: RecordedCall) -> str:
    return (
        f'<details id="{call.anchor}"><summary>{call.world_round} 巡り目 '
        f"{escape(_PHASES.get(call.phase, call.phase))} {escape(_written_summary(call))}</summary>"
        f"{_written_body(call)}{_prompt_buttons(call)}</details>"
    )


def _written_summary(call: RecordedCall) -> str:
    if not call.written:
        return "(書けなかった)"
    episodes = _episodes_of(call)
    return "、".join(str(episode.get("about") or "(見出しなし)") for episode in episodes) if episodes else ""


def _written_body(call: RecordedCall) -> str:
    texts = [str(episode.get("body") or "") for episode in _episodes_of(call)] or [
        str(value) for value in call.written.values() if isinstance(value, str)
    ]
    return "".join(f'<div class="text">{escape(text)}</div>' for text in texts)


def _episodes_of(call: RecordedCall) -> Sequence[Mapping[str, Any]]:
    episodes = call.written.get("episodes")
    return [episode for episode in episodes if isinstance(episode, dict)] if isinstance(episodes, list) else []


def _turned_down(analysis: RunAnalysis) -> list[str]:
    parts = ['<h3 id="shippai">失敗</h3>']
    known = len(analysis.hands_with_result)
    if known == 0:
        return [*parts, f'<p class="note lack">{_NO_RESULTS}</p>']
    if known < len(analysis.hands):
        parts.append(f'<p class="note lack">結果の記録がある手だけで数えた ({known} / {len(analysis.hands)} 手)</p>')
    groups = analysis.turned_down_groups()
    parts.append(f"<p>断られた手と選び間違い: {_share(analysis.share_of(TURNED_DOWN))}</p>")
    if groups:
        recovered = _share(analysis.performed_right_after_turned_down())
        parts.append(f"<p>断られた次の手で行えた: {recovered}</p>")
    for group in groups:
        repeated = "、".join(f"{name} {count} 回" for name, count in group.repeated_by().items())
        reason = f" ({group.reason_code})" if group.reason_code else ""
        parts.append(
            f'<div class="card"><b class="down-label">× {escape(_outcome_name(group.outcome) + reason)}</b> '
            f"{len(group.hands)} / {known} 手"
            f'<div class="text">{escape(group.told or "本人に出た文は無い")}</div>'
            + (f"<p>同じ文を 2 回以上: {escape(repeated)}</p>" if repeated else "")
            + f"<p>{'、'.join(_link(hand) for hand in group.hands)}</p></div>"
        )
    return parts


def _efficiency(analysis: RunAnalysis) -> list[str]:
    calls = analysis.calls
    whole = costs_of(calls)
    not_performed = [hand for hand in analysis.hands_with_result if hand.outcome not in PERFORMED]
    wasted = costs_of([*not_performed, *analysis.cut_off])
    choosing_seconds = analysis.median_choosing_seconds()
    without_choice = analysis.calls_without_choice()
    facts = {
        "呼び出し": f"{len(calls)} 回",
        "費用": _cost(whole),
        "世界で行えなかった手の費用": _money_share(wasted, whole) if analysis.hands_with_result else _NO_RESULTS,
        "キャッシュに当たった入力": _tokens(analysis.token_share("cached_tokens", "prompt_tokens")),
        "出力のうち考えた分": _tokens(analysis.token_share("reasoning_tokens", "completion_tokens")),
        "1 手の返事を待った時間 (中央値)": "記録なし" if choosing_seconds is None else f"{choosing_seconds:.1f} 秒",
        "道具を選ばずに終わった呼び出し": _share(
            Share(count=without_choice.total(), total=len(analysis.choosing_calls)), "回"
        )
        + "".join(f"、{reason} {count}" for reason, count in without_choice.items()),
    }
    groups = {"行動を選ぶ": analysis.choosing_calls}
    for phase in dict.fromkeys(call.phase for call in analysis.writings):
        groups[f"{_PHASES.get(phase, phase)}を書く"] = [call for call in analysis.writings if call.phase == phase]
    rows = "".join(
        f"<tr><td>{escape(label)}</td><td>{_share(Share(count=len(group), total=len(calls)), '回')}</td>"
        f"<td>{_money_share(costs_of(group), whole)}</td></tr>"
        for label, group in groups.items()
    )
    return [
        '<h3 id="koritsu">効率</h3>',
        f'<div class="card">{_facts(facts)}</div>',
        '<div class="card"><table><thead><tr><th>何の呼び出しか</th><th>回数</th><th>費用</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>",
    ]


def _comparison(analysis: RunAnalysis, compared: RunAnalysis) -> list[str]:
    ours, theirs = conditions_of(analysis), conditions_of(compared)
    different = [name for name in ours if ours[name] != theirs[name]]
    warning = (
        f"条件が違う: {'、'.join(different)}。数の差が何から来たかは、この表だけでは言えない"
        if different
        else "条件は同じ。同じ条件でも、LLM の返事が変わるので数は変わる"
    )
    sides = [
        {**ours, "手の数": _hand_count(analysis), **_headline(analysis)},
        {**theirs, "手の数": _hand_count(compared), **_headline(compared)},
    ]
    rows = "".join(
        f"<tr><th scope='row'>{escape(name)}</th><td>{escape(sides[0][name])}</td><td>{escape(sides[1][name])}</td></tr>"
        for name in sides[0]
    )
    return [
        '<h3 id="hikaku">ほかの run との比較</h3>',
        f'<p class="note{" lack" if different else ""}">{escape(warning)}</p>',
        '<div class="card"><table><thead><tr><th></th><th>この run</th>'
        f"<th>{escape(compared.last_run.run_id)}</th></tr></thead><tbody>{rows}</tbody></table></div>",
    ]


def _record_gaps(analysis: RunAnalysis) -> list[str]:
    gaps = [hand for hand in analysis.hands if hand.events_missing_before]
    counts = {
        "読めない行": f"{sum(len(run.unreadable_lines) for run in analysis.runs)} 件",
        "書けなかった呼び出し": _counted_at_the_end(analysis, "llm_calls_not_recorded"),
        "書けなかった結果": _counted_at_the_end(analysis, "choice_results_not_recorded"),
        "書けなかった出来事": _counted_at_the_end(analysis, "observations_not_recorded"),
        "書けなかった書き起こしの費用": _counted_at_the_end(analysis, "aux_llm_calls_not_recorded"),
        "呼び出しの記録が無い結果": f"{analysis.results_without_call()} 件",
    }
    links = "、".join(_link(hand) for hand in gaps)
    absent = [run.run_dir.name for run in analysis.runs if run.calls is None]
    return [
        '<h3 id="kake">記録の欠け</h3>',
        *(
            f'<p class="note lack">{escape(name)}: 終わりの記憶を読めない。知らせの種類と、最後の手のあとの出来事は出ていない</p>'
            for name in analysis.memories_not_read
        ),
        *(f'<p class="note lack">{escape(name)}: 呼び出しの記録がファイルごと無い</p>' for name in absent),
        f'<div class="card">{_facts(counts)}'
        f"<p>前の手から出来事がつながらない手: {_share(Share(count=len(gaps), total=len(analysis.hands)))} {links}</p></div>",
    ]


def _counted_at_the_end(analysis: RunAnalysis, name: str) -> str:
    counts = [(run.ending or {}).get(name) for run in analysis.runs]
    known = [count for count in counts if count is not None]
    return f"{sum(known)} 件" if len(known) == len(counts) else "run の終わりに数えていない"


def _all_hands(analysis: RunAnalysis) -> list[str]:
    by_round: dict[int, list[RecordedCall]] = defaultdict(list)
    for hand in analysis.hands:
        by_round[hand.world_round].append(hand)
    parts = ['<h2 id="te">すべての手</h2>']
    if len(analysis.hands_with_result) < len(analysis.hands):
        known = _share(Share(count=len(analysis.hands_with_result), total=len(analysis.hands)))
        parts.append(
            f'<p class="note lack">どうなったかの記録がある手: {known}。何も書いていない手には、記録が無い</p>'
        )
    for world_round in sorted(by_round):
        parts.append(f"<h3>{world_round} 巡り目</h3>")
        parts.extend(_hand(hand) for hand in by_round[world_round])
    return parts


def _hand(hand: RecordedCall) -> str:
    down = hand.outcome in TURNED_DOWN
    label = "down-label" if down else "done-label" if hand.outcome in PERFORMED else "note"
    outcome = (
        ""
        if hand.outcome is None
        else f'<span class="{label}">{"× " if down else ""}{escape(_outcome_name(hand.outcome))}</span>'
    )
    chosen = " / ".join(hand.chosen_values)
    speech = f'<span class="say">「{escape(str(hand.speech))}」</span>' if hand.speech else ""
    gap = (
        '<p class="note lack">前の手から出来事がつながらない。あいだの出来事は、ここには出ていないことがある</p>'
        if hand.events_missing_before
        else ""
    )
    return "".join(
        [
            f'<details id="{hand.anchor}"><summary><b>{escape(hand.name)}</b> {escape(_tool_name(hand.tool))}'
            f"{escape(f': {chosen}' if chosen else '')} "
            f"{outcome}{speech}</summary>",
            gap,
            _titled("この手の前に知ったこと", "\n".join(f"- {event}" for event in hand.learned)),
            _titled("心の声", hand.inner_thought),
            _titled("本人に出た文", hand.told),
            _titled("気づき", "\n".join((hand.result or {}).get("warnings") or [])),
            _prompt_buttons(hand),
            '<p><a href="#nagare">流れの表へ</a></p></details>',
        ]
    )


def _titled(title: str, text: str | None) -> str:
    return f'<p class="note">{title}</p><div class="text">{escape(str(text))}</div>' if text else ""


def _prompt_buttons(call: RecordedCall) -> str:
    return "".join(
        f'<button type="button" data-prompt="{call.anchor}-{part}" aria-expanded="false">{text}</button>'
        '<div class="text scroll" hidden></div>'
        for part, text in (("user", "プロンプト"), ("system", "はじめの指示 (system)"))
    )


def _link(hand: RecordedCall) -> str:
    return f'<a href="#{hand.anchor}">{hand.world_round} 巡り目 {escape(hand.name)}</a>'


def _written_card(title: str, points: Sequence[WrittenPoint] | None) -> str:
    if points is None:
        return f'<div class="card unwritten"><b>{title}</b><p>まだ書いていない。分析を頼まれたときに、AI がここに書く。</p></div>'
    body = "".join(map(_point, points)) or "<p>挙げるものは無かった。</p>"
    return f'<div class="card"><b>{title}</b> <span class="note">AI が書いた</span>{body}</div>'


def _point(point: WrittenPoint) -> str:
    quotes = "".join(
        f'<blockquote>「{escape(quote.words)}」<span class="note"> {quote.said_as}、{_link(quote.call)}</span></blockquote>'
        for quote in point.quotes
    )
    rest = {"推測": point.guess, "直し方の案": point.proposal}
    return (
        f"<h3>{escape(point.title)}</h3><p>{escape(point.confirmed)}</p>{quotes}"
        f"{''.join(f'<p><b>{name}</b>: {escape(text)}</p>' for name, text in rest.items() if text)}"
    )


def _facts(facts: Mapping[str, str]) -> str:
    return f"<dl>{''.join(_fact(name, value) for name, value in facts.items())}</dl>"


def _fact(name: str, value: str) -> str:
    return f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>"


def _mark(tool: str | None) -> str:
    return _TOOL_MARKS.get(tool or "", ("他", ""))[0]


def _tool_name(tool: str | None) -> str:
    if tool is None:
        return "道具を選ばなかった"
    return _TOOL_MARKS.get(tool, ("他", tool))[1]


def _outcome_name(outcome: str) -> str:
    return _OUTCOMES.get(outcome, outcome)


def _outcome_label(hand: RecordedCall) -> str:
    return "結果の記録なし" if hand.outcome is None else _outcome_name(hand.outcome)


def _ending_text(analysis: RunAnalysis) -> str:
    ending = analysis.last_run.ending
    if ending is None:
        return "終わりの記録が無い"
    outcome = str(ending.get("outcome"))
    error = f": {ending['error']}" if ending.get("error") else ""
    return _ENDINGS.get(outcome, outcome) + error


def _share(share: Share, unit: str = "手") -> str:
    percent = f" ({100 * share.count / share.total:.0f}%)" if share.total else ""
    return f"{share.count} / {share.total} {unit}{percent}"


def _cost(costs: CallCosts) -> str:
    if costs.calls_with_cost == 0:
        return f"記録なし (0 / {costs.calls} 回)"
    missing = costs.calls - costs.calls_with_cost
    return f"{costs.cost_usd:.3f} ドル ({costs.calls} 回" + (f"、うち {missing} 回は記録なし)" if missing else ")")


def _money_share(part: CallCosts, whole: CallCosts) -> str:
    if not whole.cost_usd:
        return "記録なし"
    return f"{part.cost_usd:.3f} / {whole.cost_usd:.3f} ドル ({100 * part.cost_usd / whole.cost_usd:.0f}%)"


def _tokens(tokens: TokenShare) -> str:
    known = tokens.calls_with_tokens
    if not tokens.whole:
        return f"記録なし (0 / {known.total} 回)" if known.count == 0 else "0 トークン"
    percent = 100 * tokens.part / tokens.whole
    return f"{tokens.part:,} / {tokens.whole:,} トークン ({percent:.0f}%)、数の記録がある {known.count} / {known.total} 回の合計"
