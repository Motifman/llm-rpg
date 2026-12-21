"""シナリオの読み込みが、treat_missing_as_passed の型を確かめ、省略時は False にすることを保証する。"""

from __future__ import annotations

import pytest


class TestStrictBooleanRejection:
    """scenario_loader が `treat_missing_as_passed` の誤った型を読込時に拒否する。"""

    def test_loader_rejects_truthy_string(self) -> None:
        """JSON の `"true"` は文字列なので、False へ縮退させず読込時に拒否する。"""
        from ai_rpg_world.infrastructure.scenario.scenario_loader import (
            ScenarioLoader,
            ScenarioLoadError,
        )

        scenario = {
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
            "item_specs": [],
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
                    "interior": {
                        "objects": [
                            {
                                "id": "bush",
                                "name": "bush",
                                "description": "d",
                                "object_type": "OTHER",
                                "state": {},
                                "interactions": [],
                            }
                        ]
                    },
                }
            ],
            "connections": [],
            "players": [{"id": "p", "name": "P", "spawn_spot": "s", "initial_items": []}],
            "game_end_conditions": {"win": [], "lose": []},
            "scenario_events": [
                {
                    "id": "ev",
                    "trigger": "ON_TICK",
                    "once": True,
                    "conditions": [
                        {
                            "condition_type": "OBJECT_STATE_TICK_AT_LEAST",
                            "target_object": "bush",
                            "state_key": "last_harvest_tick",
                            "ticks_offset": 10,
                            "treat_missing_as_passed": "true",  # 文字列 (作家ミス)
                        }
                    ],
                    "effects": [],
                }
            ],
        }
        with pytest.raises(ScenarioLoadError, match="treat_missing_as_passed"):
            ScenarioLoader().load_from_dict(scenario)


class TestScenarioLoaderIntegration:
    """scenario_loader が `treat_missing_as_passed` を正しく parse する。"""

    def test_loader_propagates_treat_missing_as_passed(self) -> None:
        """JSON 側の `treat_missing_as_passed: true` が AST のフィールドに反映される。"""
        from ai_rpg_world.infrastructure.scenario.scenario_loader import ScenarioLoader

        scenario = {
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
            "item_specs": [],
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
                    "interior": {
                        "objects": [
                            {
                                "id": "bush",
                                "name": "bush",
                                "description": "d",
                                "object_type": "OTHER",
                                "state": {"last_harvest_tick": None},
                                "interactions": [],
                            }
                        ]
                    },
                }
            ],
            "connections": [],
            "players": [{"id": "p", "name": "P", "spawn_spot": "s", "initial_items": []}],
            "game_end_conditions": {"win": [], "lose": []},
            "scenario_events": [
                {
                    "id": "ev",
                    "trigger": "ON_TICK",
                    "once": True,
                    "conditions": [
                        {
                            "condition_type": "OBJECT_STATE_TICK_AT_LEAST",
                            "target_object": "bush",
                            "state_key": "last_harvest_tick",
                            "ticks_offset": 10,
                            "treat_missing_as_passed": True,
                        }
                    ],
                    "effects": [],
                }
            ],
        }
        result = ScenarioLoader().load_from_dict(scenario)
        cond = result.scenario_events[0].conditions[0]
        assert cond.condition_type == "OBJECT_STATE_TICK_AT_LEAST"
        assert cond.treat_missing_as_passed is True

    def test_loader_default_treat_missing_as_passed_false(self) -> None:
        """flag を JSON で省略すると default の False になる。"""
        from ai_rpg_world.infrastructure.scenario.scenario_loader import ScenarioLoader

        scenario = {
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
            "item_specs": [],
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
                    "interior": {
                        "objects": [
                            {
                                "id": "bush",
                                "name": "bush",
                                "description": "d",
                                "object_type": "OTHER",
                                "state": {},
                                "interactions": [],
                            }
                        ]
                    },
                }
            ],
            "connections": [],
            "players": [{"id": "p", "name": "P", "spawn_spot": "s", "initial_items": []}],
            "game_end_conditions": {"win": [], "lose": []},
            "scenario_events": [
                {
                    "id": "ev",
                    "trigger": "ON_TICK",
                    "once": True,
                    "conditions": [
                        {
                            "condition_type": "OBJECT_STATE_TICK_AT_LEAST",
                            "target_object": "bush",
                            "state_key": "last_harvest_tick",
                            "ticks_offset": 10,
                        }
                    ],
                    "effects": [],
                }
            ],
        }
        cond = ScenarioLoader().load_from_dict(scenario).scenario_events[0].conditions[0]
        assert cond.treat_missing_as_passed is False
