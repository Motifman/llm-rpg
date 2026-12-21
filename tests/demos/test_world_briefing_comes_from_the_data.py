"""世界の前提が、手書きではなくシナリオのデータから組み立てられることを保証する。

## 写しは腐る

station_drill の ``llm_public_intro`` には、シナリオが既に持っている事実が
手で写されていた。#938 で players / spots / game_end_conditions を変えた
とき、そちらが更新されず **4 箇所ずれた**。

    「参加者 4 人のうち 1 人がインポスター」  → 実際は 5 人 / 1 人
    「クルーの勝利: タスクをすべて終える」    → 実際は 4 個中 3 個
    「タスクは 3 つ」「3 つすべて終える」     → 実際は 4 つ / 3 つ必要
    機関室の発電機がタスク一覧に無い

実 run 009 のエージェントは**存在しない世界の前提で推論していた**。

## 地図をシステムプロンプトに置く

Among Us では会議中も地図を見られる。**消えるのは操作であって、空間の
知識ではない。** 見取り図は run 中変わらないので、システムプロンプトに
置けばプレフィックスキャッシュ (設計判断 #1) に載り、実質ただで常に見える。
「会議のときは地図を出す」というフェーズ分岐を engine に書かずに済む。

移動 tick を出すのが要点。アリバイの検証がこれで初めて可能になる。
run 009 でインポスターが時刻を並べて弁明していたが、**検証する材料が誰にも
無かった**。

## 既定では出さない

初期は閉じている通路を持つシナリオが 11 本ある (abandoned_hospital は
16 部屋中 10 通路)。無条件に出すと鍵の向こうの部屋が最初から見え、探索して
見つける体験がその世界から消える。**世界によって要否が反転するので宣言に
する。**
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest

from ai_rpg_world.application.llm.services.world_briefing import (
    build_duty_roster_text,
    build_faction_summary_text,
    build_own_state_display_names,
    build_world_map_text,
)
from ai_rpg_world.infrastructure.scenario.scenario_loader import (
    ScenarioLoader,
    ScenarioLoadError,
)

_SCENARIOS = Path(__file__).resolve().parents[2] / "data" / "scenarios"
_DRILL = _SCENARIOS / "station_drill.json"


class TestTheFactsMatchTheData:
    """書かれている事実が、シナリオのデータと一致する。"""

    def test_the_objective_matches_the_declared_task_threshold(self) -> None:
        """目的文のタスク総数と必要数は、実際の終了条件と一致する。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        task_end = next(
            condition for condition in raw["game_end_conditions"]["win"] if condition["type"] == "FLAGS_SET_AT_LEAST"
        )
        total = len(task_end["required_flags"])
        required = task_end["min_set_count"]

        objective = raw["metadata"]["llm_objective_text"]
        assert f"点検は {total} 件" in objective
        assert f"うち {required} 件" in objective

    def test_all_static_task_copy_uses_the_sixteen_of_twelve_rule(self) -> None:
        """人格別の目的・当番表・終了説明も16件中12件へ揃える。

        動的な進捗は終了条件から追従する一方、これらは作者の文章なので、
        古い4件中3件が一箇所だけ残る静かな矛盾を別に見張る。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        crew_objectives = [
            player["objective"] for player in raw["players"] if player["initial_state"].get("role") == "crew"
        ]
        board = next(
            effect["parameters"]["message"]
            for spot in raw["spots"]
            for obj in spot.get("interior", {}).get("objects", [])
            if obj["id"] == "duty_board"
            for interaction in obj.get("interactions", [])
            if interaction["action_name"] == "read_board"
            for effect in interaction.get("effects", [])
            if effect["effect_type"] == "SHOW_MESSAGE"
        )
        task_end = next(
            condition for condition in raw["game_end_conditions"]["win"] if condition["type"] == "FLAGS_SET_AT_LEAST"
        )

        assert len(crew_objectives) == 6
        assert all("16 件の点検のうち 12 件" in text for text in crew_objectives)
        assert "今週の点検は 16 件" in board
        assert board.count("（共通）") == 4
        assert "16 件のうち 12 件" in board
        assert "16 件の点検のうち 12 件" in task_end["description"]
        stale = ("四つの点検のうち三つ", "この 4 つのうち 3 つ")
        assert not any(old in text for old in stale for text in crew_objectives)

    def test_every_room_starts_bright_without_stale_blackout_copy(self) -> None:
        """9区画は明るく始まり、既に壊れている照明を本文が捏造しない。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        lighting_by_room = {spot["name"]: (spot.get("atmosphere") or {}).get("lighting") for spot in raw["spots"]}
        assert lighting_by_room == {
            "観測室": "BRIGHT",
            "医務室": "BRIGHT",
            "温室": "BRIGHT",
            "通信室": "BRIGHT",
            "燃料庫": "BRIGHT",
            "集会室": "BRIGHT",
            "連絡通路": "BRIGHT",
            "物資庫": "BRIGHT",
            "機関室": "BRIGHT",
        }

        copy = "\n".join(
            (
                raw["metadata"]["llm_public_intro"],
                raw["metadata"]["llm_objective_text"],
            )
        )
        assert "照明が壊れたまま" not in copy
        assert "連絡通路と物資庫と機関室は暗い" not in copy


class TestTheMapIsThereForSpatialReasoning:
    """地図が、空間の推論に使える形で載る。"""

    def test_the_shortest_route_is_the_one_shown(self) -> None:
        """同じ相手へ複数の経路があるとき、短いほうが載る。

        アリバイの検証に使う値なので、**最短で何 tick かかるか**が要る。
        遠回りのほうを載せると「1 tick で着けるはずがない」という誤った
        指摘が成り立ってしまう。
        """

        class _Spot:
            def __init__(self, sid, name):
                self.spot_id, self.name, self.atmosphere = sid, name, None

        class _Conn:
            def __init__(self, a, b, t):
                self.from_spot_id, self.to_spot_id = a, b
                self.travel_ticks, self.is_bidirectional = t, True

        text = build_world_map_text(
            [_Spot("a", "手前"), _Spot("b", "奥")],
            # **短いほうを先に置く。** 逆にすると「最後に見た値を採る」実装
            # でも通ってしまい、テストが空振りする。
            [_Conn("a", "b", 2), _Conn("a", "b", 5)],
        )

        assert "奥 まで 2 手ぶん" in text
        assert "5 手ぶん" not in text


class TestWorldsThatDoNotDeclareIt:
    """宣言していない世界の挙動は変わらない。"""

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("show_world_map", "true", id="map_flag_as_string"),
            pytest.param("role_labels", ["crew"], id="labels_as_list"),
            pytest.param("role_labels", {"crew": ""}, id="empty_label"),
        ],
    )
    def test_a_malformed_declaration_is_rejected(self, tmp_path, field, value) -> None:
        """書き方の間違いは読み込み時に落とす。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        raw["metadata"][field] = value
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        with pytest.raises(ScenarioLoadError):
            ScenarioLoader().load_from_file(path)


class TestSectionsVanishWhenTheWorldLacksTheConcept:
    """その世界に無い概念は 1 行も出さない。"""

    def test_no_duty_section_without_duties(self) -> None:
        """担当を宣言していない世界に、割り当ての節が出ない。"""

        class _Player:
            initial_state: ClassVar[dict[str, str]] = {"role": "crew"}
            name = "誰か"

        assert build_duty_roster_text([_Player()], [], {}) == ""

    def test_no_faction_line_with_a_single_role(self) -> None:
        """役割が 1 種類しか無い世界に、内訳の行が出ない。

        全員が同じ側なら「内訳」に意味が無い。
        """

        class _Player:
            initial_state: ClassVar[dict[str, str]] = {"role": "crew"}

        assert build_faction_summary_text([_Player(), _Player()]) == ""

    def test_no_map_without_spots(self) -> None:
        """部屋が無ければ地図も出ない。"""
        assert build_world_map_text([], []) == ""

    def test_counts_are_shown_even_without_labels(self) -> None:
        """呼び名の宣言が無くても、人数だけは伝える。

        呼び名が無いからといって黙ると、**何人いる世界かも分からなくなる**。
        engine のキーを出すよりは、人数だけのほうがよい。
        """

        class _Crew:
            initial_state: ClassVar[dict[str, str]] = {"role": "crew"}

        class _Other:
            initial_state: ClassVar[dict[str, str]] = {"role": "keeper"}

        text = build_faction_summary_text([_Crew(), _Other()])

        assert "参加者は 2 人" in text
        assert "keeper" not in text


class TestDutyStateDisplayFallbacks:
    """担当の場所や物体名が欠けても、入口 action_name つきの表示を残す。"""

    @staticmethod
    def _interaction(action_name, display_label="気象を記録する"):
        condition = SimpleNamespace(required_state={"duty": "weather"})
        return SimpleNamespace(
            action_name=action_name,
            display_label=display_label,
            preconditions=(condition,),
        )

    @pytest.mark.parametrize(
        ("spot_name", "object_name", "expected"),
        (
            ("集会室", "", '気象を記録する (集会室 → "log_weather")'),
            ("", "気象記録簿", '気象を記録する ("log_weather")'),
        ),
    )
    def test_missing_names_reduce_detail_without_hiding_the_duty(self, spot_name, object_name, expected) -> None:
        """物体名が無ければ場所へ、場所も無ければ入口名だけへ縮退する。"""
        interaction = self._interaction("log_weather")
        obj = SimpleNamespace(name=object_name, interactions=(interaction,))
        spot = SimpleNamespace(spot_id="internal_hall", name=spot_name)
        interior = SimpleNamespace(objects=(obj,))

        names = build_own_state_display_names([spot], {spot.spot_id: interior}, role_labels={})

        assert names["duty=weather"] == ("担当", expected)

    def test_task_roster_uses_the_entry_from_the_flag_setting_chain(self) -> None:
        """同じ物体の別操作が先にあっても、点検系列の入口を当番表へ出す。"""
        duty_condition = SimpleNamespace(required_state={"duty": "weather"})
        unrelated = SimpleNamespace(
            action_name="read_notes",
            display_label="古いメモを読む",
            preconditions=(),
            effects=(),
        )
        entry = SimpleNamespace(
            action_name="log_weather",
            display_label="気象を記録する",
            preconditions=(duty_condition,),
            effects=(),
        )
        flag_effect = SimpleNamespace(
            effect_type="SET_FLAG",
            parameters={"flag_name": "task_weather"},
        )
        completion = SimpleNamespace(
            action_name="log_weather_3",
            display_label="気象記録を仕上げる",
            preconditions=(duty_condition,),
            effects=(flag_effect,),
        )
        obj = SimpleNamespace(name="気象記録簿", interactions=(unrelated, entry, completion))
        spot = SimpleNamespace(spot_id="hall", name="集会室")
        interior = SimpleNamespace(objects=(obj,))
        player = SimpleNamespace(name="モリ", initial_state={"duty": "weather"})

        roster = build_duty_roster_text([player], [spot], {spot.spot_id: interior})

        assert "担当: モリ — 気象を記録する (集会室)" in roster
        assert "古いメモを読む" not in roster

    @pytest.mark.parametrize("later_action", ("log_weather_2", "log_weather_3", "log_weather_pretend"))
    def test_later_steps_are_ignored_even_when_declared_before_the_entry(self, later_action) -> None:
        """宣言順にかかわらず、途中段・仕上げ・偽装でなく入口名を表示する。"""
        later = self._interaction(later_action, "後続の表示")
        entry = self._interaction("log_weather")
        obj = SimpleNamespace(
            name="気象記録簿",
            interactions=(later, entry),
        )
        spot = SimpleNamespace(spot_id="hall", name="集会室")
        interior = SimpleNamespace(objects=(obj,))

        names = build_own_state_display_names([spot], {spot.spot_id: interior}, role_labels={})

        assert names["duty=weather"] == (
            "担当",
            '気象を記録する (集会室の気象記録簿 → "log_weather")',
        )
