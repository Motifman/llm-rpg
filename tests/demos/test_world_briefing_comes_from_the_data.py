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

import pytest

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
