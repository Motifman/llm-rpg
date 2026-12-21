"""でたらめに行動するエージェントでシナリオを回し、組み合わせの穴を実 run の前に見つける (#1557)。

全員が :class:`RandomLlmClient` で、提示された tool と候補からシードに従って行動を
選ぶ。次を見つけたら、そのシードは失敗として、tick と行動の並びを添えて出す。

- ``exception``: 例外が ``advance_tick`` の外まで抜けて run が止まった。または、世界の tick が
  1 体ぶんの例外を取りやめて run を続けた (trace の ``world_tick_unit_failed``、#1558)。または、
  非同期のハンドラが run の途中で失敗したか、受付の上限で仕事を断った (trace の
  ``async_event_delivery_failed``、design_decisions D1824-16)。理由ごとの件数はシードの行に出す
- ``swallowed_exception``: ツールの中で想定外の例外が握られ、trace にだけ残った
- ``logged_error``: engine が ERROR 以上のログを出した
- ``leak``: エージェントへの文に、内部の番号やシナリオの ID が出た
- ``check``: シナリオごとに足した検査 (``extra_checks``) が文を返した
- ``unreadable_candidates``: 候補表にスタブが読み戻せない行があった。でたらめな行動が黙って減る
- ``stranger_name``: 手番の人が名前を知らない相手の名前が、その人への文に出た (#1581)
- ``unrecorded_action``: 1 手を出したのに、どこにも行動の結果が記録されなかった。本人の【直近の出来事】に出ない

漏れは、メッセージの本文とツール定義の説明文の両方で探す。Issue にしてまだ直っていない穴は
``KNOWN_HOLES`` に書く。見つけても run を失敗にせず、Issue 番号を添えて出す。

同じシード・同じ tick 数・同じコードなら、同じ行動の並びになる。世界の乱数
(``SCENARIO_RANDOM_SEED``) にも同じシードを渡す。

    uv run python scripts/fuzz_scenario_with_random_agents.py \\
        --scenario data/scenarios/mine_village_v2.yaml --seeds 0-19

``--ticks`` を省くと、巡りの数はシナリオごとの表 (``ROUNDS_BY_SCENARIO``) で決まる。
"""

from __future__ import annotations

import argparse
import functools
import json
import logging
import os
import re
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SMOKE_STUB_PROFILE = REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub.json"
GAME_WORLD_STUB_PROFILE = REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json"

#: 内部の番号が文に出た形。「スポット 19」「到達不能: 16 → 19」「spot_id=3」「tick=20」、
#: 世界の外の日付「2026-10-10 22:56」。
INTERNAL_NUMBER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:スポット|オブジェクト|プレイヤー|アイテム|エンティティ)\s*(?:ID\s*)?[#:=：]?\s*\d+"),
    re.compile(r"(?<![\d:])\d+\s*(?:→|->)\s*\d+(?![\d:])"),
    re.compile(r"\b[a-z]+_id\b\s*[=:：]?\s*\d+"),
    re.compile(r"\b(?:Spot|Object|Player|Item|Entity)Id\b"),
    re.compile(r"\btick\s*[=:：]\s*\d+"),
    re.compile(r"\b20\d\d-\d\d-\d\d\b"),
)

#: 世界の tick で 1 体ぶんの例外を取りやめて run を続けたときの trace (#1558)。止まらなくても例外として数える。
WORLD_TICK_UNIT_FAILED = "world_tick_unit_failed"

#: 非同期のハンドラの失敗の trace (design_decisions D1824-16)。
ASYNC_EVENT_DELIVERY_FAILED = "async_event_delivery_failed"
#: そのうち、run の途中で記憶が欠ける理由。run を終えるときに終わらなかったもの (shutdown、shutdown_timeout) は
#: 件数だけ出し、穴 (exception の findings) にしない。
ASYNC_EVENT_DELIVERY_HOLE_REASONS = frozenset({"prepare_failed", "handler_failed", "application_failed", "capacity"})

#: Being 側の短期記憶へ写せなかったうち、規則の崩れか想定外の例外を表す理由 (design_decisions D1824-7)。
#: 記憶の道具や 1 手の無い結果のような、決めたとおりに写さないものは数えない。
BEING_SHORT_TERM_MEMORY_NOT_COPIED = "being_short_term_memory_not_copied"
BROKEN_COPY_REASONS = frozenset({"memory_rule", "contract_violation", "unpaired_result", "unexpected_error"})

#: ターンの文を見て、穴を見つけたら説明の文を返す検査。シナリオごとに足す。
TurnCheck = Callable[["TurnView"], Iterable[str]]


@dataclass(frozen=True)
class TurnView:
    """1 回の LLM 呼び出しで、エージェントに見えていたもの。"""

    tick: int
    texts: tuple[str, ...]
    player_id: int | None = None


@dataclass(frozen=True)
class FuzzAction:
    tick: int
    player_id: int
    tool: str
    arguments: Mapping[str, Any]
    who: str | None = None

    def describe(self) -> str:
        args = json.dumps(
            {k: v for k, v in self.arguments.items() if k != "inner_thought"},
            ensure_ascii=False,
            sort_keys=True,
        )
        return f"tick {self.tick} {self.who or f'P{self.player_id}'} {self.tool} {args}"


@dataclass(frozen=True)
class FuzzFinding:
    kind: str
    tick: int
    detail: str
    known_issue: int | None = None


@dataclass(frozen=True)
class KnownHole:
    """Issue にしてまだ直っていない穴。見つけても run を失敗にせず、Issue 番号を添えて出す。"""

    issue: int
    kind: str
    pattern: re.Pattern[str]


#: 直したら消す。残すと、同じ形が再発しても見逃す。新しい穴が紛れないよう、形はなるべく狭く書く。
KNOWN_HOLES: tuple[KnownHole, ...] = ()


def classify(finding: FuzzFinding, known_holes: Sequence[KnownHole]) -> FuzzFinding:
    for hole in known_holes:
        if hole.kind == finding.kind and hole.pattern.search(finding.detail):
            return FuzzFinding(finding.kind, finding.tick, finding.detail, hole.issue)
    return finding


DEFAULT_ROUNDS = 40
#: 結末が既定の巡りより後に決まるシナリオ。シナリオの YAML に置くと、世界が読まない欄になる。
#: 廃坑の山村 v2 は、倒れてから 30 巡りで死ぬので、奥で倒れた人が死ぬまで回す (#2536)。
ROUNDS_BY_SCENARIO: Mapping[str, int] = {"forbidden_library_v2": 90, "mine_village_v2": 80}
#: でたらめな人が、まだ訪れていない行き先へ寄るシナリオ。廃坑の山村 v2 は寄らないと坑道の奥へ行かない。
#: 観測所 v2 は寄ると人が散らばり、話し合いと死の道筋を通る回数が半分ほどに減るので載せない (#2536)。
EXPLORING_SCENARIOS: frozenset[str] = frozenset({"mine_village_v2"})
#: 手順の人が待つのをやめ、連鎖をたどりはじめる巡り。廃坑の山村 v2 は、籠が早く上がると run が終わって、
#: 奥で倒れた人が死ぬまでの道筋を通らない。40 巡り待つと、20 シードで籠が上がり、倒れた・死んだも保てた (#2543)。
CHAIN_FROM_ROUND_BY_SCENARIO: Mapping[str, int] = {"mine_village_v2": 40}


def chain_for(scenario: Path) -> Any:
    """でたらめな人では届かない結末へ、1 人に連鎖をたどらせる。残りの人はでたらめなまま (#2543)。"""
    from ai_rpg_world.experiment.infrastructure.chain_following import (
        ActionChain,
        ArrivedAt,
        ChainStep,
        Holding,
    )

    def interact(target: str, how: str, **details: str) -> dict[str, Any]:
        return {"target": target, "how": how, **({"details": details} if details else {})}

    lamp_lit = (
        ChainStep("interact", interact("カンテラ", "油を足して灯す"), Holding("カンテラの灯")),
        ChainStep("hold_item", {"item": "カンテラの灯"}),
    )
    chains = {
        "mine_village_v2": (
            "あなたはハル、",
            (
                ChainStep("travel_to", {"destination": "鉱山会社の事務所"}, ArrivedAt("鉱山会社の事務所")),
                ChainStep(
                    "interact", interact("金庫", "番号を合わせて金庫を開ける", code="1907"), Holding("昇降機の起動鍵")
                ),
                *lamp_lit,
                ChainStep("travel_to", {"destination": "機械室"}, ArrivedAt("機械室")),
                ChainStep("interact", interact("発電機", "燃料の缶を注ぐ")),
                ChainStep("interact", interact("発電機", "発電機を動かす")),
                ChainStep("travel_to", {"destination": "昇降機の乗り場"}, ArrivedAt("昇降機の乗り場")),
                ChainStep("set_sub_location", {"move": "籠に乗り込む"}),
                *lamp_lit,
                ChainStep("interact", interact("籠の操作盤", "鍵を差して昇降機を動かす")),
            ),
        ),
    }
    if scenario.stem not in chains:
        return None
    persona, steps = chains[scenario.stem]
    return ActionChain(persona=persona, from_round=CHAIN_FROM_ROUND_BY_SCENARIO[scenario.stem], steps=steps)


#: 0 failed でも、通っていない道筋は何も見ていない (#2533)。数えるのは、run が確定した世界のドメインイベント。
FELL = "倒れた"
DIED = "死んだ"
STAGE_CHANGED = "段階が変わった"
DECISION_STARTED = "投票が開いた"
DECISION_CLOSED = "投票が締まった"
OUTCOME_DECIDED = "結末が決まった人"
PATHS = (FELL, DIED, STAGE_CHANGED, DECISION_STARTED, DECISION_CLOSED, OUTCOME_DECIDED)


class PathsTakenCounted:
    def __init__(self, outcome_ids: Iterable[str] = ()) -> None:
        from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome, PersonOutcomeDecidedEvent
        from ai_rpg_world.game_world.domain.person.person_vitals_events import PersonDiedEvent, PersonFellEvent
        from ai_rpg_world.game_world.domain.world_progress.group_decision import (
            GroupDecisionReachedEvent,
            GroupDecisionStartedEvent,
            GroupDecisionUnresolvedEvent,
        )
        from ai_rpg_world.game_world.domain.world_progress.world_stage import WorldStageChangedEvent

        self._path_of: tuple[tuple[type, str], ...] = (
            (PersonFellEvent, FELL),
            (PersonDiedEvent, DIED),
            (WorldStageChangedEvent, STAGE_CHANGED),
            (GroupDecisionStartedEvent, DECISION_STARTED),
            (GroupDecisionReachedEvent, DECISION_CLOSED),
            (GroupDecisionUnresolvedEvent, DECISION_CLOSED),
            (PersonOutcomeDecidedEvent, OUTCOME_DECIDED),
        )
        self._counts = {path: 0 for path in PATHS}
        self._decided = PersonOutcomeDecidedEvent
        self._declared = DeclaredOutcome
        self._outcomes = {outcome_id: 0 for outcome_id in outcome_ids}

    def receive(self, events: Iterable[object]) -> None:
        for event in events:
            for event_type, path in self._path_of:
                if isinstance(event, event_type):
                    self._counts[path] += 1
            # 死んだ結末は「死んだ」の道筋で数えているので、作者が宣言した結末だけを数える
            if isinstance(event, self._decided) and isinstance(event.outcome, self._declared):
                outcome_id = event.outcome.outcome.outcome_id.value
                self._outcomes[outcome_id] = self._outcomes.get(outcome_id, 0) + 1

    def counts(self) -> dict[str, int]:
        return dict(self._counts)

    def outcomes(self) -> dict[str, int]:
        return dict(self._outcomes)


def declared_outcome_ids(nouns: Any) -> tuple[str, ...]:
    return tuple(outcome.outcome_id.value for outcome in nouns.all_outcomes())


def paths_not_declared(nouns: Any) -> frozenset[str]:
    missing: set[str] = set()
    if not nouns.all_world_stages():
        missing.add(STAGE_CHANGED)
    if not nouns.all_group_decisions():
        missing |= {DECISION_STARTED, DECISION_CLOSED}
    return frozenset(missing)


def describe_path(path: str, count: int, seeds: int, *, declared: bool) -> str:
    if not declared:
        return f"{path}: シナリオに無い"
    unit = "人" if path == OUTCOME_DECIDED else "回"
    if count == 0:
        return f"{path}: 0 {unit} (この道筋は見ていない)"
    return f"{path}: {count} {unit} ({seeds} シードで通った)"


def describe_strangers_seen(turns: int, *, wears_name_tags: bool) -> str:
    if wears_name_tags:
        return "知らない名前の漏れ: 名札のある世界なので見ていない"
    unseen = " (知らない名前の漏れは見ていない)" if turns == 0 else ""
    return f"名前を知らない人がいたターン: {turns} 回{unseen}"


def describe_outcome(outcome_id: str, people: int, seeds: int) -> str:
    if people == 0:
        return f"結末 {outcome_id}: 0 人 (この結末は見ていない)"
    return f"結末 {outcome_id}: {people} 人 ({seeds} シードで至った)"


@dataclass
class FuzzResult:
    scenario: str
    seed: int
    max_world_ticks: int
    reached_tick: int = 0
    actions: list[FuzzAction] = field(default_factory=list)
    findings: list[FuzzFinding] = field(default_factory=list)
    #: 名前を知らない相手が、見た目で文に出た手番の数。0 なら ``stranger_name`` の検査は何も見ていない。
    strangers_seen: int = 0
    #: 全員の名前が見える世界。知らない名前の漏れが無いので、``stranger_name`` の検査をしない。
    wears_name_tags: bool = False
    #: 非同期のハンドラの失敗の件数を理由ごとに。穴にしない理由も数える。
    async_event_delivery_failures: dict[str, int] = field(default_factory=dict)
    #: 道筋ごとに通った回数。古い世界では数えないので None。
    paths_taken: dict[str, int] | None = None
    #: シナリオが宣言していないので、通りようのない道筋。
    paths_not_declared: frozenset[str] = frozenset()
    #: シナリオが宣言した結末ごとに、その結末に至った人数。古い世界では数えないので None。
    outcomes_reached: dict[str, int] | None = None

    @property
    def failed(self) -> bool:
        return any(f.known_issue is None for f in self.findings)

    @property
    def known_issues(self) -> list[int]:
        return sorted({f.known_issue for f in self.findings if f.known_issue is not None})

    def report(self, *, last_actions: int = 20) -> str:
        """失敗の再現に要るもの (シナリオ・シード・tick・行動の並び・見つけたもの) を文にする。"""
        head = (
            f"{self.scenario} seed={self.seed} ticks={self.max_world_ticks} "
            f"reached={self.reached_tick} actions={len(self.actions)}"
        )
        known = " known=" + ",".join(f"#{n}" for n in self.known_issues) if self.known_issues else ""
        if self.async_event_delivery_failures:
            known += " async_failures=" + ",".join(
                f"{reason}:{count}" for reason, count in sorted(self.async_event_delivery_failures.items())
            )
        if self.paths_taken is not None:
            known += " paths=" + ",".join(
                f"{path}:{'シナリオに無い' if path in self.paths_not_declared else self.paths_taken[path]}"
                for path in PATHS
            )
        if self.outcomes_reached is not None:
            known += " outcomes=" + ",".join(f"{outcome}:{people}" for outcome, people in self.outcomes_reached.items())
        if not self.failed:
            return f"OK   {head}{known}"
        lines = [f"FAIL {head}{known}"]
        lines += [f"  [{f.kind}] tick {f.tick}: {f.detail}" for f in self.findings if f.known_issue is None]
        first_tick = min(f.tick for f in self.findings if f.known_issue is None)
        upto = [a for a in self.actions if a.tick <= first_tick][-last_actions:]
        lines.append(f"  直前までの行動 (最後の {len(upto)} 件):")
        lines += [f"    {a.describe()}" for a in upto]
        return "\n".join(lines)


def scenario_identifiers(scenario_path: Path) -> frozenset[str]:
    """シナリオ JSON の ``id`` に書かれた英字の識別子。エージェントへの文に出たら漏れ。"""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "id" and isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]*_[a-z0-9_]+", value):
                    found.add(value)
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(scenario_path.read_text(encoding="utf-8")))
    return frozenset(found)


def scenario_action_names(scenario_path: Path) -> frozenset[str]:
    """シナリオ JSON に宣言された操作名 (``action_name``)。"""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            value = node.get("action_name")
            if isinstance(value, str) and value:
                found.add(value)
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(json.loads(scenario_path.read_text(encoding="utf-8")))
    return frozenset(found)


def find_action_names_in_action_lines(text: str, action_names: Iterable[str]) -> list[str]:
    """行動の行のうち、行動の要約か成功の結果に操作名が出ている行を返す (#1564)。

    操作名はツールに渡す値として候補の行や呼び出しの続き行にも出るので、``find_leaks`` では漏れにしない。
    本人の経験として記憶へ流れる要約 (``[行動]`` から ``→`` まで) と、世界で起きたことを語る成功の結果
    (``[結果]`` の後) には出てはいけない (design_decisions 57)。失敗の結果は、本人が渡した値や渡せる値を
    示すので拾わない。
    """
    pattern = _identifier_pattern(action_names)
    if pattern is None:
        return []
    found: list[str] = []
    for line in text.splitlines():
        _, marker, rest = line.partition("[行動] ")
        if not marker:
            continue
        summary, _, outcome = rest.partition(" → ")
        succeeded = outcome.partition("[結果] ")[2]
        if pattern.search(summary) or pattern.search(succeeded):
            found.append(line.strip())
    return found


def find_leaks(text: str, identifiers: Iterable[str]) -> list[str]:
    """文のうち、内部の番号かシナリオの ID が出ている行を返す。"""
    id_pattern = _identifier_pattern(identifiers)
    leaks: list[str] = []
    for line in text.splitlines():
        if any(p.search(line) for p in INTERNAL_NUMBER_PATTERNS) or (id_pattern and id_pattern.search(line)):
            leaks.append(line.strip())
    return leaks


def unreadable_candidate_lines(text: str) -> list[str]:
    """【現在選べる対象引数】の表のうち、スタブが読み戻せなかった行。あれば、でたらめな行動が黙って減っている。"""
    from ai_rpg_world.application.llm.services.dynamic_argument_candidates import (
        parse_dynamic_argument_candidate_table,
    )

    lines = text.splitlines()
    if "【現在選べる対象引数】" not in lines:
        return []
    start = lines.index("【現在選べる対象引数】") + 1
    rows = []
    for line in lines[start:]:
        if not line.startswith("- "):
            break
        rows.append(line)
    return rows[len(parse_dynamic_argument_candidate_table(text)) :]


def tool_texts(tools: Sequence[Mapping[str, Any]]) -> list[str]:
    """ツール定義のうち、エージェントが読む説明文と enum の値。"""
    texts: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key == "description" and isinstance(value, str):
                    texts.append(value)
                elif key == "enum" and isinstance(value, list):
                    texts.append(" ".join(map(str, value)))
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(list(tools))
    return texts


_SESSION_PLAYER = re.compile(r":p(\d+)$")


def player_of_session(session_id: object) -> int | None:
    """LLM 呼び出しの会話 ID の末尾 (``:p<番号>``) から、手番の人を読む。"""
    match = _SESSION_PLAYER.search(session_id) if isinstance(session_id, str) else None
    return int(match.group(1)) if match else None


def stranger_names_in(texts: Iterable[str], unknown: Mapping[str, str]) -> tuple[list[str], bool]:
    """名前を知らない相手 (名前 → 見た目) の名前が出ている行と、見た目が 1 つでも出ていたかを返す。

    聞いた言葉 (「」の中) に出る名前は、そのまま聞こえてよいので数えない。
    """
    found: list[str] = []
    seen = False
    for text in texts:
        for line in text.splitlines():
            outside = re.sub(r"「[^」]*」|『[^』]*』", "", line)
            if any(name in outside for name in unknown):
                found.append(line.strip())
            if any(look in line for look in unknown.values()):
                seen = True
    return found, seen


def leak_shape(line: str) -> str:
    """時刻・数字を伏せた形。同じ漏れが tick ごとに数字だけ変えて何度も出るのを 1 件にまとめる。"""
    line = re.sub(r"^- \[Day [^\]]*\]\s*", "", line)
    return re.sub(r"\d+", "N", line)


def _identifier_pattern(identifiers: Iterable[str]) -> re.Pattern[str] | None:
    return _compiled_identifier_pattern(frozenset(identifiers))


# 1 手番に何度も同じ ID の集合で呼ばれるので、組み直さない。
@functools.lru_cache(maxsize=8)
def _compiled_identifier_pattern(identifiers: frozenset[str]) -> re.Pattern[str] | None:
    ids = sorted(identifiers, key=lambda name: (-len(name), name))
    if not ids:
        return None
    return re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(map(re.escape, ids)) + r")(?![A-Za-z0-9_])")


def _smoke_stub_runtime_config(seed: int, profile_path: Path = SMOKE_STUB_PROFILE) -> Any:
    from ai_rpg_world.application.llm.wiring.resolved_runtime_config import ResolvedLlmRuntimeConfig

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    # 待ちの上限を 1 tick にして、全員が毎 tick 行動する。同じ tick 数で試す組み合わせを増やすため。
    # 実 LLM と実の判定は呼ばない。profile の他の設定 (記憶の部品など) はそのまま使う。
    values = {
        **profile["runtime_config"],
        "LLM_CLIENT": "stub",
        "TYPED_JUDGMENT_PROVIDER": "stub",
        "SCENARIO_RANDOM_SEED": seed,
        "LLM_IDLE_TIMEOUT_TICKS": 1,
    }
    rendered = {key: ("1" if v else "0") if isinstance(v, bool) else str(v) for key, v in values.items()}
    return ResolvedLlmRuntimeConfig.from_mapping(values=rendered)


class _ErrorLogCollector(logging.Handler):
    def __init__(self, clock: Callable[[], int]) -> None:
        super().__init__(level=logging.ERROR)
        self._clock = clock
        self.records: list[tuple[int, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        detail = record.getMessage()
        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            detail = f"{detail} ({type(exc).__name__}: {exc})"
        self.records.append((self._clock(), f"{record.name}: {detail}"))


def _compact(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)[:300]


def _swallowed_exception(payload: Mapping[str, Any]) -> str | None:
    nested = payload.get("tool_trace_payload")
    for source in (payload, nested if isinstance(nested, Mapping) else {}):
        exc_type = source.get("tool_exception_type")
        if exc_type:
            return f"{exc_type} at {source.get('tool_exception_location')}/{source.get('tool_exception_stage')}"
    if payload.get("error_code") == "SYSTEM_ERROR":
        return f"SYSTEM_ERROR: {payload.get('result_summary')}"
    return None


def _describe_exception(exc: BaseException) -> str:
    chain = [exc]
    while chain[-1].__cause__ is not None and len(chain) < 5:
        chain.append(chain[-1].__cause__)
    causes = " <= ".join(f"{type(e).__name__}: {e}" for e in chain)
    return f"{causes} [{_src_frames(chain[-1])}]"


def _src_frames(exc: BaseException, limit: int = 4) -> str:
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if "/ai_rpg_world/" in f.filename]
    return " <- ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames[-limit:]))


def run_random_agents(
    scenario_path: Path,
    *,
    seed: int,
    max_world_ticks: int,
    extra_checks: Sequence[TurnCheck] = (),
    known_holes: Sequence[KnownHole] = KNOWN_HOLES,
    profile_path: Path = SMOKE_STUB_PROFILE,
) -> FuzzResult:
    """シナリオを、全員でたらめに行動させて ``max_world_ticks`` まで回す。"""
    result = FuzzResult(scenario=scenario_path.stem, seed=seed, max_world_ticks=max_world_ticks)
    identifiers = scenario_identifiers(scenario_path)
    action_names = scenario_action_names(scenario_path)
    seen_leaks: set[str] = set()

    saved_tick_loop = os.environ.get("SPOT_GRAPH_TICK_LOOP_ENABLED")
    os.environ["SPOT_GRAPH_TICK_LOOP_ENABLED"] = "false"
    try:
        _drive(
            scenario_path,
            seed,
            max_world_ticks,
            extra_checks,
            result,
            identifiers,
            action_names,
            seen_leaks,
            profile_path,
        )
    finally:
        if saved_tick_loop is None:
            os.environ.pop("SPOT_GRAPH_TICK_LOOP_ENABLED", None)
        else:
            os.environ["SPOT_GRAPH_TICK_LOOP_ENABLED"] = saved_tick_loop
    result.findings = [classify(f, known_holes) for f in result.findings]
    return result


def _drive(
    scenario_path: Path,
    seed: int,
    max_world_ticks: int,
    extra_checks: Sequence[TurnCheck],
    result: FuzzResult,
    identifiers: frozenset[str],
    action_names: frozenset[str],
    seen_leaks: set[str],
    profile_path: Path = SMOKE_STUB_PROFILE,
) -> None:
    from ai_rpg_world.application.llm.ports.llm_client_port import ILLMClient
    from ai_rpg_world.application.llm.services.llm_client_random import RandomLlmClient
    from ai_rpg_world.application.trace.recorder import NullTraceRecorder
    from ai_rpg_world.presentation.spot_graph_game.runtime_manager import GameRuntimeManager
    from ai_rpg_world.presentation.spot_graph_game.schemas import (
        CharacterCreateRequest,
        SessionCreateRequest,
    )

    with tempfile.TemporaryDirectory() as tmp:
        mgr = GameRuntimeManager(
            scenarios_dir=scenario_path.parent,
            characters_path=Path(tmp) / "characters.json",
            runtime_config=_smoke_stub_runtime_config(seed, profile_path),
        )
        char = mgr.create_character(CharacterCreateRequest(name="fuzz"))
        summary = mgr.create_session(SessionCreateRequest(world_id=scenario_path.stem, character_ids=[char.id]))
        state = mgr._sessions[summary.session_id]
        runtime = state.runtime
        recorded_by_player = _count_recorded_action_results(runtime)
        recorded_before_action: dict[int, int] = {}
        # 非同期のハンドラの失敗は裏のスレッドから trace に残る。件数の加算が重ならないよう囲む。
        async_failures_lock = threading.Lock()

        def on_trace(kind: str, tick: int | None, player_id: int | None, payload: Mapping[str, Any]) -> None:
            if kind == "action":
                result.actions.append(
                    FuzzAction(
                        int(tick or 0),
                        int(player_id or 0),
                        str(payload.get("tool")),
                        dict(payload.get("arguments") or {}),
                    )
                )
                recorded_before_action[int(player_id or 0)] = recorded_by_player.get(int(player_id or 0), 0)
            elif kind == WORLD_TICK_UNIT_FAILED:
                result.findings.append(
                    FuzzFinding("exception", int(tick or 0), f"世界の tick で 1 体ぶん取りやめた: {_compact(payload)}")
                )
            elif kind == ASYNC_EVENT_DELIVERY_FAILED:
                reason = str(payload.get("reason"))
                with async_failures_lock:
                    failures = result.async_event_delivery_failures
                    failures[reason] = failures.get(reason, 0) + 1
                if reason in ASYNC_EVENT_DELIVERY_HOLE_REASONS:
                    result.findings.append(
                        FuzzFinding("exception", int(tick or 0), f"非同期のハンドラが失敗した: {_compact(payload)}")
                    )
            elif kind == BEING_SHORT_TERM_MEMORY_NOT_COPIED and payload.get("reason") in BROKEN_COPY_REASONS:
                result.findings.append(
                    FuzzFinding("exception", int(tick or 0), f"Being 側の短期記憶へ写せなかった: {_compact(payload)}")
                )
            elif kind == "action_result":
                swallowed = _swallowed_exception(payload)
                if swallowed:
                    result.findings.append(
                        FuzzFinding("swallowed_exception", int(tick or 0), f"{payload.get('tool')}: {swallowed}")
                    )
                before = recorded_before_action.pop(int(player_id or 0), None)
                if before is not None and recorded_by_player.get(int(player_id or 0), 0) == before:
                    result.findings.append(
                        FuzzFinding(
                            "unrecorded_action",
                            int(tick or 0),
                            f"{payload.get('tool')} (success={payload.get('success')}): 行動の結果がどこにも記録されなかった",
                        )
                    )

        class _Recorder(NullTraceRecorder):
            def record(self, kind, *, tick=None, player_id=None, **payload):  # type: ignore[override]
                event = super().record(kind, tick=tick, player_id=player_id, **payload)
                on_trace(str(kind), tick, player_id, payload)
                return event

        random_client = RandomLlmClient(seed)

        class _ObservedClient(ILLMClient):
            """エージェントに見えていた文を検査してから、でたらめな選択を返す。"""

            def invoke(self, messages, tools, tool_choice="required", **kwargs):  # type: ignore[override]
                tick = runtime.current_tick()
                texts = tuple(str(m.get("content") or "") for m in messages)
                viewer = player_of_session(kwargs.get("session_id"))
                if viewer is None:
                    result.findings.append(
                        FuzzFinding("check", tick, "手番の人を会話 ID から読めず、名前の漏れを確かめられない")
                    )
                else:
                    try:
                        unknown = _unknown_names(runtime, viewer)
                    except Exception as exc:  # noqa: BLE001
                        result.findings.append(
                            FuzzFinding("check", tick, f"名前を知らない相手を数えられない: {_describe_exception(exc)}")
                        )
                        unknown = {}
                    named, seen = stranger_names_in((*texts, *tool_texts(tools)), unknown)
                    result.strangers_seen += int(seen)
                    for line in named:
                        shape = "stranger:" + leak_shape(line)
                        if shape not in seen_leaks:
                            seen_leaks.add(shape)
                            result.findings.append(FuzzFinding("stranger_name", tick, f"P{viewer}: {line}"))
                unreadable = unreadable_candidate_lines(texts[-1] if texts else "")
                if unreadable:
                    result.findings.append(FuzzFinding("unreadable_candidates", tick, unreadable[0]))
                for text in (*texts, *tool_texts(tools)):
                    for line in (
                        *find_leaks(text, identifiers),
                        *find_action_names_in_action_lines(text, action_names),
                    ):
                        shape = leak_shape(line)
                        if shape not in seen_leaks:
                            seen_leaks.add(shape)
                            result.findings.append(FuzzFinding("leak", tick, line))
                for check in extra_checks:
                    for detail in check(TurnView(tick=tick, texts=texts, player_id=viewer)):
                        result.findings.append(FuzzFinding("check", tick, detail))
                return random_client.invoke(messages, tools, tool_choice, **kwargs)

        state.llm_wiring.llm_client = _ObservedClient()
        runtime.set_trace_recorder(_Recorder())
        errors = _ErrorLogCollector(runtime.current_tick)
        engine_logger = logging.getLogger("ai_rpg_world")
        saved_level = engine_logger.level
        # 外側で root の level を絞っていても、ERROR は捨てられる前にここで拾う。
        engine_logger.setLevel(min(engine_logger.getEffectiveLevel(), logging.ERROR))
        engine_logger.addHandler(errors)
        try:
            for pid in runtime.get_player_ids():
                state.llm_wiring.llm_turn_trigger.schedule_turn(pid)
            iterations = 0
            while runtime.current_tick() < max_world_ticks and iterations < max_world_ticks * 2:
                iterations += 1
                tick = runtime.current_tick()
                try:
                    runtime.advance_tick()
                except Exception as exc:  # noqa: BLE001
                    result.findings.append(FuzzFinding("exception", tick, _describe_exception(exc)))
                    break
            result.reached_tick = runtime.current_tick()
        finally:
            engine_logger.removeHandler(errors)
            engine_logger.setLevel(saved_level)
        result.findings += [FuzzFinding("logged_error", t, d) for t, d in errors.records]


def _count_recorded_action_results(runtime: Any) -> dict[int, int]:
    """行動の結果の記録先に積まれた件数を、人ごとに数える。記録先への入口はここ 1 つ。"""
    store = runtime._action_result_store
    counts: dict[int, int] = {}
    append = store.append

    def counting_append(player_id: Any, *args: Any, **kwargs: Any) -> Any:
        counts[int(player_id.value)] = counts.get(int(player_id.value), 0) + 1
        return append(player_id, *args, **kwargs)

    store.append = counting_append
    return counts


def _unknown_names(runtime: Any, viewer: int) -> dict[str, str]:
    """手番の人が名前を知らない相手の、名前 → 見た目。"""
    from ai_rpg_world.domain.player.value_object.player_id import PlayerId

    acquaintances = getattr(runtime, "_player_acquaintances", None)
    if acquaintances is None:
        return {}
    unknown: dict[str, str] = {}
    for pid in runtime.get_player_ids():
        if int(pid.value) == viewer:
            continue
        name = runtime.get_player_name(pid)
        call = acquaintances.call_name(PlayerId(viewer), pid)
        if call != name:
            unknown[name] = call
    return unknown


def _profile_world(profile_path: Path) -> str | None:
    world = json.loads(profile_path.read_text(encoding="utf-8")).get("world")
    return None if world is None else str(world)


def game_world_identifiers(scenario_path: Path) -> frozenset[str]:
    import yaml

    from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

    nouns = load_scenario(scenario_path).design.nouns
    found = {
        *(c.person_id.value for c in nouns.all_characters()),
        *(f.flag_id.value for f in nouns.all_flags()),
        *(s.spot_id.value for s in nouns.all_spots()),
        *(p.passage_id.value for p in nouns.all_passages()),
        *(o.object_id.value for o in nouns.all_objects()),
        *(s.section_id.value for s in nouns.all_sections()),
    }
    source = yaml.safe_load(scenario_path.read_text(encoding="utf-8")) or {}
    for section in ("item_specs", "happenings", "reactions", "person_interactions", "groupings"):
        keys = source.get(section) or {}
        if isinstance(keys, dict):
            found.update(str(key) for key in keys)
    return frozenset(i for i in found if re.fullmatch(r"[a-z][a-z0-9]*_[a-z0-9_]+", i))


def run_random_agents_in_game_world(
    scenario_path: Path,
    *,
    seed: int,
    max_world_ticks: int,
    profile_path: Path,
    known_holes: Sequence[KnownHole] = KNOWN_HOLES,
) -> FuzzResult:
    from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply
    from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
    from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
    from ai_rpg_world.experiment.infrastructure.chain_following import ChainFollowing
    from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
    from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
    from ai_rpg_world.experiment.infrastructure.llm_call_capture import current_label
    from ai_rpg_world.experiment.infrastructure.random_action_choosing import CandidateTable, RandomActionChoosing
    from ai_rpg_world.experiment.infrastructure.stranger_names_watched import StrangerNamesWatched
    from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

    scenario = load_scenario(scenario_path)
    result = FuzzResult(
        scenario=scenario_path.stem,
        seed=seed,
        max_world_ticks=max_world_ticks,
        paths_not_declared=paths_not_declared(scenario.design.nouns),
    )
    identifiers = game_world_identifiers(scenario_path)
    strangers = StrangerNamesWatched(scenario)
    result.wears_name_tags = strangers.wears_name_tags
    seen_leaks: set[str] = set()
    seen_unreadable: set[str] = set()
    seen_stranger_names: set[str] = set()
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    values = {
        **profile.get("runtime_config", {}),
        "LLM_CLIENT": "stub",
        "SCENARIO_RANDOM_SEED": seed,
    }
    settings = GameWorldPlaySettings.from_runtime_config(
        {key: ("1" if v else "0") if isinstance(v, bool) else str(v) for key, v in values.items()}
    )
    holder: dict[str, GameWorldPlay] = {}
    last_seen_tick = [0]

    def now() -> int:
        if "play" in holder:
            last_seen_tick[0] = holder["play"].now().value
        return last_seen_tick[0]

    class _Watched(ActionChoosingCompletion):
        def __init__(self, inner: ActionChoosingCompletion) -> None:
            self._inner = inner

        def choose_action(
            self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
        ) -> ActionChoosingReply:
            tick = now()
            texts = (*(m["content"] for m in messages), *tool_texts(tools))
            reader = current_label()
            assert reader is not None
            for line in strangers.lines_naming_strangers(reader.person, texts):
                shape = f"{reader.name}: {leak_shape(line)}"
                if shape not in seen_stranger_names:
                    seen_stranger_names.add(shape)
                    result.findings.append(FuzzFinding("stranger_name", tick, f"{reader.name}: {line[:200]}"))
            for text in texts:
                for line in find_leaks(text, identifiers):
                    if line not in seen_leaks:
                        seen_leaks.add(line)
                        result.findings.append(FuzzFinding("leak", tick, line[:200]))
            for line in CandidateTable.read(messages[-1]["content"]).unreadable_lines:
                if line not in seen_unreadable:
                    seen_unreadable.add(line)
                    result.findings.append(FuzzFinding("unreadable_candidates", tick, line[:200]))
            reply = self._inner.choose_action(messages, tools, reasoning_off=reasoning_off)
            if reply.tool_call is not None:
                result.actions.append(
                    FuzzAction(
                        tick,
                        0,
                        reply.tool_call.tool_name,
                        dict(reply.tool_call.arguments),
                        reader.name,
                    )
                )
            return reply

    choosing: ActionChoosingCompletion = RandomActionChoosing(seed, explores=scenario_path.stem in EXPLORING_SCENARIOS)
    if (chain := chain_for(scenario_path)) is not None:
        choosing = ChainFollowing(choosing, chain, now)
    errors = _ErrorLogCollector(lambda: last_seen_tick[0])
    root = logging.getLogger()
    root.addHandler(errors)
    try:
        try:
            play = GameWorldPlay(
                scenario_path=scenario_path,
                scenario=scenario,
                scenario_hash=scenario_path.stem,
                settings=settings,
                writers=GameWorldWriters(
                    action_choosing=_Watched(choosing),
                    episode_writer=ScriptedEpisodeWriter(),
                    backstory_writer=ScriptedBackstoryWriter(),
                ),
                round_limit=max_world_ticks,
                turns_at_once=False,
            )
            holder["play"] = play
            paths = PathsTakenCounted(declared_outcome_ids(scenario.design.nouns))
            play.watch_committed_events(paths)
            play.watch_committed_events(strangers)
            try:
                played = play.play()
            finally:
                result.paths_taken = paths.counts()
                result.outcomes_reached = paths.outcomes()
                result.strangers_seen = strangers.turns_seeing_strangers
        # 1 つのシードで落ちても、残りのシードとまとめの行は出す
        except Exception as exc:
            # 落ちた play は世界のファイルを閉じているので、問い直さず最後に読めた tick を使う
            result.findings.append(FuzzFinding("exception", last_seen_tick[0], _describe_exception(exc)))
        else:
            result.reached_tick = played.last_tick.value
            for reason in played.failed_choices:
                result.findings.append(FuzzFinding("swallowed_exception", result.reached_tick, reason[:300]))
            result.async_event_delivery_failures = dict(played.writing_failures)
            for reason, count in played.writing_failures.items():
                if reason in ASYNC_EVENT_DELIVERY_HOLE_REASONS:
                    result.findings.append(
                        FuzzFinding("exception", result.reached_tick, f"memory writing {reason} x{count}")
                    )
    finally:
        root.removeHandler(errors)
    result.findings += [FuzzFinding("logged_error", tick, detail[:300]) for tick, detail in errors.records]
    result.findings = [classify(f, known_holes) for f in result.findings]
    return result


def rounds_for(scenario: Path, explicit: int | None) -> int:
    if explicit is not None:
        return explicit
    return ROUNDS_BY_SCENARIO.get(scenario.stem, DEFAULT_ROUNDS)


def _parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            lo, hi = part.split("-", 1)
            seeds.extend(range(int(lo), int(hi) + 1))
        else:
            seeds.append(int(part))
    return seeds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", type=Path, action="append", required=True)
    parser.add_argument("--seeds", default="0-9", help="例: 0-19 / 3,7,11")
    parser.add_argument(
        "--ticks", type=int, default=None, help=f"省くとシナリオごとの既定 (表に無ければ {DEFAULT_ROUNDS})"
    )
    parser.add_argument(
        "--profile",
        type=Path,
        default=None,
        help="runtime_config を読む実験 profile。省くとシナリオの形式で決める。LLM と判定はスタブに差し替える",
    )
    args = parser.parse_args(argv)

    plans: list[tuple[Path, bool, Path]] = []
    for scenario in args.scenario:
        game_world = scenario.suffix.lower() in {".yaml", ".yml"}
        profile = args.profile or (GAME_WORLD_STUB_PROFILE if game_world else SMOKE_STUB_PROFILE)
        if (_profile_world(profile) == "game_world") != game_world:
            parser.error(
                f"{scenario} は{'新しい世界 (YAML)' if game_world else '古い世界 (JSON)'}のシナリオですが、"
                f"{profile} は{'古い世界' if game_world else '新しい世界'}の profile です。"
                "FUZZ_PROFILE (--profile) を外すと、シナリオに合う profile で回します"
            )
        plans.append((scenario, game_world, profile))

    logging.getLogger().addHandler(logging.NullHandler())
    results: list[FuzzResult] = []
    for scenario, game_world, profile in plans:
        ticks = rounds_for(scenario, args.ticks)
        for seed in _parse_seeds(args.seeds):
            if game_world:
                result = run_random_agents_in_game_world(
                    scenario, seed=seed, max_world_ticks=ticks, profile_path=profile
                )
            else:
                result = run_random_agents(scenario, seed=seed, max_world_ticks=ticks, profile_path=profile)
            results.append(result)
            print(result.report(), flush=True)
    print(summarize(results))
    return 1 if any(r.failed for r in results) else 0


def summarize(results: Sequence[FuzzResult]) -> str:
    """見つけた穴を形ごとにまとめ、どのシードの何 tick で最初に出たかを並べる。"""
    shapes: dict[tuple[str, str, str], list[tuple[int, int]]] = {}
    for result in results:
        for finding in result.findings:
            label = finding.kind if finding.known_issue is None else f"{finding.kind} 既知 #{finding.known_issue}"
            key = (result.scenario, label, leak_shape(finding.detail))
            shapes.setdefault(key, []).append((result.seed, finding.tick))
    failed = sum(r.failed for r in results)
    lines = [f"== {len(results)} run(s), {failed} failed, {len(shapes)} distinct finding(s)"]
    for (scenario, kind, shape), hits in sorted(shapes.items(), key=lambda item: -len(item[1])):
        seeds = sorted({seed for seed, _ in hits})
        first_seed, first_tick = min(hits, key=lambda hit: (hit[1], hit[0]))
        lines.append(
            f"{scenario} [{kind}] seeds={len(seeds)} (first: seed {first_seed} tick {first_tick}) {shape[:200]}"
        )
    lines += paths_taken_lines(results)
    return "\n".join(lines)


def paths_taken_lines(results: Sequence[FuzzResult]) -> list[str]:
    by_scenario: dict[str, list[FuzzResult]] = {}
    for result in results:
        if result.paths_taken is not None:
            by_scenario.setdefault(result.scenario, []).append(result)
    lines: list[str] = []
    for scenario, runs in by_scenario.items():
        lines.append(f"== {scenario}: 通った道筋 ({len(runs)} run の合計)")
        for path in PATHS:
            taken = [run.paths_taken[path] for run in runs if run.paths_taken is not None]
            declared = path not in runs[0].paths_not_declared
            lines.append(f"  {describe_path(path, sum(taken), sum(n > 0 for n in taken), declared=declared)}")
        strangers_seen = sum(run.strangers_seen for run in runs)
        lines.append(f"  {describe_strangers_seen(strangers_seen, wears_name_tags=runs[0].wears_name_tags)}")
        for outcome_id in runs[0].outcomes_reached or {}:
            reached = [(run.outcomes_reached or {}).get(outcome_id, 0) for run in runs]
            lines.append(f"  {describe_outcome(outcome_id, sum(reached), sum(n > 0 for n in reached))}")
    return lines


if __name__ == "__main__":
    sys.exit(main())
