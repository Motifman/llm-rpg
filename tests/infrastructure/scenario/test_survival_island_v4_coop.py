"""survival_island_v4_coop の静的な読み込み・地図品質を保証する。"""

from __future__ import annotations

import heapq
import json
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.infrastructure.scenario.spot_map_validator import (
    KeySpotRequirement,
    MapValidationConfig,
    validate_spot_map,
)

_SCENARIOS = Path(__file__).resolve().parents[3] / "data" / "scenarios"
_V3_PATH = _SCENARIOS / "survival_island_v3_coop.json"
_V4_PATH = _SCENARIOS / "survival_island_v4_coop.json"


@pytest.fixture(scope="module")
def raw_v4() -> dict[str, Any]:
    return json.loads(_V4_PATH.read_text(encoding="utf-8"))


class TestSurvivalIslandV4MapValidation:
    """v4 の座標・接続品質を spot map validator で固定する。"""

    def test_validator_accepts_v4_without_errors_or_distance_mismatch(self, raw_v4) -> None:
        """距離係数 1.6 の検査で error と travel_ticks 距離不整合を出さない。"""
        result = validate_spot_map(
            raw_v4,
            MapValidationConfig(
                start_spot_id="campsite",
                key_spots=(KeySpotRequirement("summit"),),
                distance_to_tick_ratio=1.6,
            ),
        )

        assert result.ok is True
        assert result.errors == []
        assert result.skipped_checks == []
        assert result.metrics["positioned_spot_count"] == 25
        assert result.metrics["area_count"] == 6
        assert result.metrics["distant_cue_count"] == 1
        assert result.metrics["indoor_spots"] == [
            "cave_entry",
            "cave_inner",
            "lone_hut",
            "observation_outpost_ruins",
            "plane_wreck",
        ]
        assert result.metrics["is_outdoor_undeclared_spots"] == [
            "cave_entry",
            "cave_inner",
            "lone_hut",
            "observation_outpost_ruins",
            "plane_wreck",
        ]
        assert result.metrics["unreachable_spots"] == []
        assert result.metrics["cycle_rank"] == 9
        assert result.metrics["articulation_spots"] == [
            "cave_entry",
            "foothills",
            "highland_spring",
            "mountain_path",
            "observation_outpost_ruins",
            "shipwreck_beach",
        ]
        assert "TRAVEL_TICKS_DISTANCE_MISMATCH" not in {issue.code for issue in result.warnings}
        assert "SPOT_AREA_ID_MISSING" not in {issue.code for issue in result.warnings}
        assert "AREA_CENTROID_UNAVAILABLE" not in {issue.code for issue in result.errors}
        assert not {issue.code for issue in result.errors if issue.code.startswith("DISTANT_CUE")}

    def test_v3_and_v4_hidden_cove_are_not_indoor_by_default(self, raw_v4) -> None:
        """memo A/B 既定の v3 と本命 v4 の隠し入江は、どちらも屋内扱いで山影を隠さない。"""
        raw_v3 = json.loads(_V3_PATH.read_text(encoding="utf-8"))

        v3_result = validate_spot_map(raw_v3)
        v4_result = validate_spot_map(raw_v4)

        assert "hidden_cove" not in v3_result.metrics["indoor_spots"]
        assert "hidden_cove" not in v3_result.metrics["is_outdoor_undeclared_spots"]
        assert "hidden_cove" not in v4_result.metrics["indoor_spots"]
        assert "hidden_cove" not in v4_result.metrics["is_outdoor_undeclared_spots"]


class TestSurvivalIslandV4CoveCarving:
    """hidden_cove の東ルート案内断片が read 系 interaction として配置されていることを保証する。"""

    def test_cove_carving_reveals_east_route_without_existing_consumer(self, raw_v4) -> None:
        """cove_carving は east_route_revealed を立てるが、現時点では参照側を持たない知識フラグである。"""
        interaction = _find_interaction(raw_v4, "hidden_cove", "cove_carving", "read_carving")

        assert interaction["display_label"] == "刻み跡を読む"
        assert interaction["witness_observation_message"] == "{actor}が入江の岩肌の刻み跡を読んでいる。"
        effect_types = [effect["effect_type"] for effect in interaction["effects"]]
        assert effect_types == ["CHANGE_OBJECT_STATE", "SET_FLAG", "SHOW_MESSAGE"]
        flag_effect = interaction["effects"][1]
        assert flag_effect["parameters"] == {"flag_name": "east_route_revealed"}
        assert _flag_reference_count(raw_v4, "east_route_revealed") == 1


class TestSurvivalIslandV4SignalHints:
    """狼煙の人数・素材要件を探索で読める形にし、存在しない素材への誤誘導を防ぐ。"""

    def test_notice_board_read_message_hints_two_person_signal_fire(self, raw_v4) -> None:
        """拠点の板切れを読むと、山頂の狼煙は二人で守る必要があると物語内文面で分かる。"""
        interaction = _find_interaction(raw_v4, "campsite", "camp_notice_board", "read_notice")

        assert interaction["effects"] == [
            {
                "effect_type": "SHOW_MESSAGE",
                "parameters": {
                    "message": (
                        "板切れには先に流れ着いた誰かの走り書きが残っている——"
                        "「狼煙ハ一人デハ守レヌ。頂ハ風ガ強イ。二人デ火ヲ囲メ」"
                    )
                },
            }
        ]

    def test_foothills_carving_read_message_hints_three_driftwood_requirement(self, raw_v4) -> None:
        """山麓の石積みを読むと、狼煙には流木が三本必要だと物語内文面で分かる。"""
        interaction = _find_interaction(raw_v4, "foothills", "trail_cairn", "read_carving")

        assert interaction["effects"] == [
            {
                "effect_type": "SHOW_MESSAGE",
                "parameters": {
                    "message": (
                        "石にたどたどしく彫られた覚え書き——"
                        "「頂ノ狼煙ニ細切レノ流木ハ役立タヌ。三本ハ焚カネバ煙ハ谷ヲ越エヌ」"
                    )
                },
            }
        ]

    def test_light_signal_driftwood_failure_does_not_suggest_nonexistent_thick_wood(self, raw_v4) -> None:
        """light_signal の流木不足文面は、存在しない太い流木という別素材を示唆しない。"""
        interaction = _find_interaction(raw_v4, "summit", "signal_fire_pit", "light_signal")
        driftwood_condition = next(
            condition for condition in interaction["preconditions"] if condition.get("state_key") == "driftwood_stacked"
        )

        assert driftwood_condition["failure_message"] == "流木が足りない。3 本は要る。"
        assert "太い" not in driftwood_condition["failure_message"]


class TestSurvivalIslandV4SignalDeposits:
    """狼煙台が持ち寄り式の材料蓄積を宣言し、旧個人所持経路を残さない。"""

    def test_signal_pit_declares_deposit_actions_and_object_state_gate(self, raw_v4) -> None:
        """流木・枯れ葉は all 投入 action を持ち、点火は object.state の累積数を見る。"""
        driftwood = _find_interaction(raw_v4, "summit", "signal_fire_pit", "add_driftwood")
        leaves = _find_interaction(raw_v4, "summit", "signal_fire_pit", "add_dry_leaves")
        light = _find_interaction(raw_v4, "summit", "signal_fire_pit", "light_signal")

        assert driftwood["display_label"] == "流木を狼煙台に積む"
        assert driftwood["witness_observation_message"] == ("{actor}が狼煙台に流木を積み上げた。")
        assert driftwood["effects"][0] == {
            "effect_type": "DEPOSIT_ITEM_TO_OBJECT",
            "parameters": {
                "item_spec": "driftwood",
                "target_object": "signal_fire_pit",
                "state_key": "driftwood_stacked",
                "quantity": "all",
            },
        }
        assert leaves["display_label"] == "枯れ葉を狼煙台に敷く"
        assert leaves["witness_observation_message"] == ("{actor}が狼煙台に枯れ葉を敷いた。")
        assert [condition["condition_type"] for condition in light["preconditions"]] == [
            "OBJECT_STATE",
            "OBJECT_STATE_INT_AT_LEAST",
            "OBJECT_STATE_INT_AT_LEAST",
            "HAS_ITEM",
            "PLAYERS_AT_SPOT",
        ]
        assert not {
            effect["parameters"].get("item_spec")
            for effect in light["effects"]
            if effect["effect_type"] == "REMOVE_ITEM"
        } & {"driftwood", "dry_leaves"}

    def test_signal_pit_has_no_action_that_removes_deposited_materials(self, raw_v4) -> None:
        """投入は一方通行というユーザ判断を固定し、積んだ材料を降ろす action を置かない。"""
        pit = next(
            obj
            for spot in raw_v4["spots"]
            if spot["id"] == "summit"
            for obj in spot["interior"]["objects"]
            if obj["id"] == "signal_fire_pit"
        )

        assert [i["action_name"] for i in pit["interactions"]] == [
            "add_driftwood",
            "add_dry_leaves",
            "light_signal",
        ]

    def test_public_intro_and_objective_do_not_explain_the_solution(self, raw_v4) -> None:
        """持ち寄り方は世界の object 表示から発見させ、公開導入と目的文へ答えを書かない。"""
        for text in (
            raw_v4["metadata"]["llm_public_intro"],
            raw_v4["metadata"]["llm_objective_text"],
        ):
            assert "持ち寄" not in text
            assert "狼煙台に積" not in text


class TestSurvivalIslandV4WaterSources:
    """v4 の水源 interaction が失敗時に原因と復帰条件を読める文面を返すことを保証する。"""

    def test_spring_source_drink_water_failure_message_is_cause_based(self, raw_v4) -> None:
        """湧水の口が再利用待ちのとき、満杯などの誤った原因ではなく時間待ちを伝える。"""
        interaction = _find_interaction(raw_v4, "highland_spring", "spring_source", "drink_water")
        condition = interaction["preconditions"][0]

        assert condition["condition_type"] == "OBJECT_STATE"
        assert condition["required_state"] == {"available": True}
        assert condition["failure_message"] == "今汲んだばかりだ。少し時間を置こう。"


class TestSurvivalIslandV4ExplorePayoff:
    """v4 の explore が主要 spot で空振りし続けないよう discoverable_items を配置する。"""

    def test_major_spots_define_discoverable_items_with_small_payoff_scope(
        self,
        raw_v4,
    ) -> None:
        """8 spot に食料・水・火素材・道具素材の一度きり探索報酬を置き、強報酬は除外する。"""
        expected = {
            ("shipwreck_beach", "driftwood"): ("SEARCH_COUNT", 1, None),
            ("tidal_pools", "shellfish"): ("SEARCH_COUNT", 1, None),
            ("rocky_shore", "sharp_stone"): ("SEARCH_COUNT", 2, None),
            ("forest_clearing", "dry_leaves"): ("SEARCH_COUNT", 1, None),
            ("forest_stream", "fresh_water"): ("SEARCH_COUNT", 1, None),
            ("tall_oak", "vine_rope"): ("SEARCH_COUNT", 2, None),
            ("swamp", "vine_rope"): ("HAS_ITEM", 1, "bone_knife"),
            ("cave_entry", "flint"): ("SEARCH_COUNT", 2, None),
        }

        for (spot_id, item_spec), (
            condition_type,
            required_search_count,
            required_item,
        ) in expected.items():
            item = _find_discoverable_item(raw_v4, spot_id, item_spec)
            condition = item["discovery_condition"]
            assert condition["condition_type"] == condition_type
            assert condition.get("required_search_count", 1) == required_search_count
            if required_item is None:
                assert "required_item" not in condition
            else:
                assert condition["required_item"] == required_item
            assert item["description"].strip()

        all_discoverable_specs = {
            item["item_spec"]
            for spot in raw_v4["spots"]
            for item in (spot.get("interior") or {}).get("discoverable_items", [])
        }
        assert all_discoverable_specs.isdisjoint({"first_aid", "fishing_rod", "treasure_compass"})


class TestSurvivalIslandV4SurvivalEconomy:
    """v4 の移動時間変更が救助窓に対して破綻しないことを粗く固定する。"""

    def test_shortest_campsite_to_summit_route_still_fits_rescue_window(self, raw_v4) -> None:
        """拠点から山頂への最短移動だけで救助窓 144/192 tick を不可能にしない。"""
        travel_ticks, route = _shortest_path(raw_v4, "campsite", "summit")

        assert travel_ticks == 9
        assert route == [
            "campsite_to_river_mouth",
            "river_mouth_to_upper",
            "upper_to_spring",
            "spring_to_foothills",
            "foothills_to_path",
            "path_to_summit",
        ]
        rescue_ticks = [
            rule["trigger"]["tick"] for rule in raw_v4["player_outcome_rules"] if rule["outcome"] == "RESCUED"
        ]
        stranded_tick = next(
            rule["trigger"]["tick"] for rule in raw_v4["player_outcome_rules"] if rule["outcome"] == "STRANDED"
        )
        assert travel_ticks < rescue_ticks[0]
        assert stranded_tick == 240


def _find_spot(raw: dict[str, Any], spot_id: str) -> dict[str, Any]:
    for spot in raw["spots"]:
        if spot["id"] == spot_id:
            return spot
    raise AssertionError(f"spot not found: {spot_id}")


def _find_object(raw: dict[str, Any], spot_id: str, object_id: str) -> dict[str, Any]:
    interior = _find_spot(raw, spot_id).get("interior") or {}
    for obj in interior.get("objects", []):
        if obj["id"] == object_id:
            return obj
    raise AssertionError(f"object not found: {spot_id}/{object_id}")


def _find_interaction(
    raw: dict[str, Any],
    spot_id: str,
    object_id: str,
    action_name: str,
) -> dict[str, Any]:
    for interaction in _find_object(raw, spot_id, object_id).get("interactions", []):
        if interaction["action_name"] == action_name:
            return interaction
    raise AssertionError(f"interaction not found: {spot_id}/{object_id}.{action_name}")


def _find_discoverable_item(
    raw: dict[str, Any],
    spot_id: str,
    item_spec: str,
) -> dict[str, Any]:
    interior = _find_spot(raw, spot_id).get("interior") or {}
    for item in interior.get("discoverable_items", []):
        if item["item_spec"] == item_spec:
            return item
    raise AssertionError(f"discoverable item not found: {spot_id}/{item_spec}")


def _flag_reference_count(raw: Any, flag_name: str) -> int:
    if isinstance(raw, dict):
        return sum(
            (1 if key == "flag_name" and value == flag_name else 0) + _flag_reference_count(value, flag_name)
            for key, value in raw.items()
        )
    if isinstance(raw, list):
        return sum(_flag_reference_count(item, flag_name) for item in raw)
    return 0


def _shortest_path(raw: dict[str, Any], start: str, goal: str) -> tuple[int, list[str]]:
    graph: dict[str, list[tuple[str, int, str]]] = {spot["id"]: [] for spot in raw["spots"]}
    for connection in raw["connections"]:
        source = connection["from"]
        target = connection["to"]
        travel_ticks = int(connection.get("travel_ticks", 1))
        edge_id = connection["id"]
        graph[source].append((target, travel_ticks, edge_id))
        if connection.get("is_bidirectional", True):
            graph[target].append((source, travel_ticks, edge_id))

    queue: list[tuple[int, str, list[str]]] = [(0, start, [])]
    visited: set[str] = set()
    while queue:
        distance, spot_id, route = heapq.heappop(queue)
        if spot_id in visited:
            continue
        visited.add(spot_id)
        if spot_id == goal:
            return distance, route
        for next_spot, travel_ticks, edge_id in graph[spot_id]:
            if next_spot not in visited:
                heapq.heappush(queue, (distance + travel_ticks, next_spot, route + [edge_id]))
    raise AssertionError(f"route not found: {start}->{goal}")
