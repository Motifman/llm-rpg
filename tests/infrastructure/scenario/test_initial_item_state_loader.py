"""シナリオ JSON の `initial_items` に initial state を仕込めることのテスト。

Phase 4-D で `InitialItemSpec` を導入し、loader が以下 2 形式を受け付ける:

- `"spec_string_id"` (文字列): state なし。Phase 4-A 以前と完全互換
- `{"spec": "spec_string_id", "state": {...}}`: per-instance state を仕込む

どちらも `InitialItemSpec(spec_id, state)` に正規化される。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.infrastructure.scenario.scenario_loader import (
    ScenarioLoader,
    ScenarioLoadError,
)


def _scenario_with_initial_items(initial_items_raw) -> dict:
    """1 player + 任意の initial_items を持つ最小シナリオ。"""
    return {
        "scenario_format_version": "1.0",
        "metadata": {
            "id": "x",
            "title": "x",
            "description": "x",
            "theme": "x",
            "difficulty": "easy",
            "estimated_ticks": 1,
            "author": "x",
            "tags": [],
        },
        "item_specs": [
            {"id": "torch", "name": "松明", "description": "d", "category": "MATERIAL"},
            {"id": "match", "name": "マッチ", "description": "d", "category": "MATERIAL"},
        ],
        "environment": {
            "weather": {
                "enabled": False,
                "initial": {"weather_type": "CLEAR", "intensity": 0.0},
                "update_interval_ticks": 100,
                "announce_changes": False,
            },
        },
        "spots": [
            {
                "id": "s",
                "name": "S",
                "description": "d",
                "category": "OTHER",
                "atmosphere": {"lighting": "DIM", "temperature": "NORMAL"},
                "interior": {"objects": []},
            }
        ],
        "connections": [],
        "players": [
            {
                "id": "p",
                "name": "P",
                "spawn_spot": "s",
                "initial_items": initial_items_raw,
            }
        ],
        "game_end_conditions": {"win": [], "lose": []},
    }


class TestInitialItemSpecParsing:
    """`initial_items` の各形式が `InitialItemSpec` に正しく正規化される。"""

    def test_string_form_has_empty_state(self) -> None:
        """文字列形式は state を空 dict として正規化される (旧シナリオと互換)。"""
        result = ScenarioLoader().load_from_dict(_scenario_with_initial_items(["torch"]))
        spawn = result.player_spawns[0]
        assert len(spawn.initial_items) == 1
        item = spawn.initial_items[0]
        assert item.spec_id.value == result.id_mapper.get_int("item_spec", "torch")
        assert item.state == {}

    def test_dict_form_with_state(self) -> None:
        """dict 形式は spec + state を正しく分離する。"""
        result = ScenarioLoader().load_from_dict(
            _scenario_with_initial_items(
                [
                    {"spec": "torch", "state": {"lit": False, "fuel": 100}},
                ]
            )
        )
        item = result.player_spawns[0].initial_items[0]
        assert item.spec_id.value == result.id_mapper.get_int("item_spec", "torch")
        assert item.state == {"lit": False, "fuel": 100}

    def test_dict_form_without_state_key_defaults_to_empty(self) -> None:
        """dict 形式でも state キーが無ければ空 dict (state なしの dict 表記も許容)。"""
        result = ScenarioLoader().load_from_dict(_scenario_with_initial_items([{"spec": "torch"}]))
        item = result.player_spawns[0].initial_items[0]
        assert item.state == {}

    def test_mixed_string_and_dict_forms(self) -> None:
        """同じ players entry 内で文字列形式と dict 形式の混在を許容する。"""
        result = ScenarioLoader().load_from_dict(
            _scenario_with_initial_items(
                [
                    "torch",
                    {"spec": "match", "state": {"used": False}},
                ]
            )
        )
        items = result.player_spawns[0].initial_items
        assert len(items) == 2
        assert items[0].state == {}  # 文字列形式
        assert items[1].state == {"used": False}  # dict 形式


class TestInitialItemSpecValidation:
    """`initial_items` の不正な形式は `ScenarioLoadError` で拒否される。"""

    def test_dict_without_spec_rejected(self) -> None:
        """dict 形式で `spec` キーが無いと拒否。"""
        with pytest.raises(ScenarioLoadError, match="spec is required"):
            ScenarioLoader().load_from_dict(_scenario_with_initial_items([{"state": {"lit": True}}]))

    def test_state_not_dict_rejected(self) -> None:
        """`state` が dict 以外なら拒否。"""
        with pytest.raises(ScenarioLoadError, match="state must be an object"):
            ScenarioLoader().load_from_dict(
                _scenario_with_initial_items(
                    [
                        {"spec": "torch", "state": "lit=true"},
                    ]
                )
            )

    def test_non_string_non_dict_rejected(self) -> None:
        """文字列でも dict でもない要素 (null, int 等) は拒否。"""
        with pytest.raises(ScenarioLoadError, match="must be a string or object"):
            ScenarioLoader().load_from_dict(_scenario_with_initial_items([42]))
