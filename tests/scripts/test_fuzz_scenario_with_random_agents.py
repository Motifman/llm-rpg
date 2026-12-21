"""でたらめに行動するエージェントで回す入口が、穴を見つけて、シード・tick・行動の並びで再現できる形で出すことを保証する。

漏れの見つけ方と、見つけたもののまとめ方を見る。run を回して見つけるところは test_fuzz_game_world.py が見る。
"""

from __future__ import annotations

import re

import pytest
from scripts.fuzz_scenario_with_random_agents import (
    FuzzFinding,
    FuzzResult,
    KnownHole,
    classify,
    find_leaks,
    summarize,
    tool_texts,
)


class TestCleanRun:
    """穴を見つけなかった run の報告を保証する。"""

    def test_a_run_without_findings_is_reported_as_ok(self) -> None:
        """何も見つけなかった run は、OK とシナリオ・シード・tick 数の 1 行で出す。"""
        result = FuzzResult("s", 5, 10, reached_tick=10)

        assert result.report() == "OK   s seed=5 ticks=10 reached=10 actions=0"


class TestDetectsLeaks:
    """内部の番号やシナリオの ID がエージェントへの文に出たら見つける。"""

    @pytest.mark.parametrize(
        "line",
        [
            "到達不能: 16 → 19",
            "スポット 19 へは行けない",
            "spot_id=3 が見つからない",
            "今ターンは行動を控えた: tick=20",
            "メモ (追加: 2026-10-10 22:56)",
            "SpotId が不正",
        ],
    )
    def test_known_leak_shapes_are_found(self, line: str) -> None:
        """実 run や点検で見た漏れの形は、どれも漏れとして拾う。"""
        assert find_leaks(line, ()) == [line]

    @pytest.mark.parametrize(
        "line",
        [
            "現在時刻: Day 1 深夜 0:30",
            "[Day 1 10:00] → [Day 1 10:30]",
            "HP: 良好（100/100）",
            '- "北の坑道の水門" [水門を開ける → "open_gate_a"]',
            "メモを追加しました（ID: defb57…）",
        ],
    )
    def test_ordinary_prompt_lines_are_not_leaks(self, line: str) -> None:
        """時刻・体の数値・渡すための操作名・memo の印は、漏れとして拾わない。"""
        assert find_leaks(line, frozenset({"plaza_to_garden"})) == []


class TestToolDescriptions:
    """ツール定義の説明文も、エージェントが読む文として漏れを探す。"""

    def test_descriptions_and_enum_values_of_nested_properties_are_collected(self) -> None:
        """ツールと引数の説明文、enum の値を集め、その中の「スポット 19」を漏れとして拾える。"""
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "travel_to",
                    "description": "移動する。",
                    "parameters": {
                        "properties": {
                            "destination_label": {"type": "string", "description": "行き先 (例: スポット 19)"},
                            "speed": {"type": "string", "enum": ["walk", "run"]},
                        }
                    },
                },
            }
        ]

        texts = tool_texts(tools)

        assert texts == ["移動する。", "行き先 (例: スポット 19)", "walk run"]
        assert find_leaks(texts[1], ()) == ["行き先 (例: スポット 19)"]


class TestSummary:
    """複数シードの結果を、穴の形ごとにまとめる。"""

    def test_same_shape_from_different_seeds_is_one_line_with_the_earliest_seed(self) -> None:
        """数字だけ違う同じ漏れが 2 つのシードで出たら 1 行にまとめ、最も早い tick のシードを示す。"""
        results = [
            FuzzResult("s", 1, 10, findings=[FuzzFinding("leak", 5, "待った: tick=5")]),
            FuzzResult("s", 2, 10, findings=[FuzzFinding("leak", 3, "待った: tick=3")]),
            FuzzResult("s", 3, 10),
        ]

        text = summarize(results)

        assert text.splitlines() == [
            "== 3 run(s), 2 failed, 1 distinct finding(s)",
            "s [leak] seeds=2 (first: seed 2 tick 3) 待った: tick=N",
        ]


_PLANTED_HOLE = KnownHole(9001, "leak", re.compile(r"看板に「スポット 19」"))


class TestKnownHoles:
    """Issue にした穴は、見つけても run を失敗にせず、Issue 番号を添えて出す。"""

    def test_a_known_leak_is_tagged_with_its_issue_and_does_not_fail_the_run(self) -> None:
        """既知の穴の形に合う漏れだけなら、OK の行にその Issue 番号を添える。"""
        finding = classify(FuzzFinding("leak", 3, "広場。看板に「スポット 19」と書いてある。"), [_PLANTED_HOLE])
        result = FuzzResult("s", 1, 10, reached_tick=10, findings=[finding])

        assert finding.known_issue == 9001
        assert not result.failed
        assert result.report() == "OK   s seed=1 ticks=10 reached=10 actions=0 known=#9001"

    def test_an_unknown_leak_beside_a_known_one_still_fails_the_run(self) -> None:
        """既知の穴と一緒に新しい漏れが出たら失敗にし、新しい漏れだけを並べる。"""
        findings = [
            classify(FuzzFinding("leak", 2, "看板に「スポット 19」"), [_PLANTED_HOLE]),
            classify(FuzzFinding("leak", 4, "到達不能: 16 → 19"), [_PLANTED_HOLE]),
        ]
        result = FuzzResult("s", 1, 10, reached_tick=10, findings=findings)

        assert result.failed
        assert result.report().splitlines()[:2] == [
            "FAIL s seed=1 ticks=10 reached=10 actions=0 known=#9001",
            "  [leak] tick 4: 到達不能: 16 → 19",
        ]

    def test_known_shape_of_another_kind_is_not_excused(self) -> None:
        """既知の穴は種類まで合わせる。同じ形が例外の文に出ても、既知の漏れとしては扱わない。"""
        finding = classify(FuzzFinding("exception", 3, "RuntimeError: 看板に「スポット 19」"), [_PLANTED_HOLE])

        assert finding.known_issue is None
