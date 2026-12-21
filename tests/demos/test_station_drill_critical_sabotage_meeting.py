"""会議開始が宣言された致命的妨害だけを解除し、全員へ知らせることを保証する。"""

from __future__ import annotations

import json
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"
_MANUAL_RESTORE = "レバーが噛み合い、配管に熱が戻る音がした。"
_MEETING_RESTORE = "凍結は止まった。配管に熱が戻っている。"


def test_meeting_resolution_is_declared_as_effects_not_a_second_boolean() -> None:
    """状態遷移は resolution 一箇所に置き、会議と同期操作は同じ flag を参照する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    conditions = {entry["flag"]: entry for entry in raw["ongoing_conditions"]}
    restore_group = next(group for group in raw["synchronized_action_groups"] if group["id"] == "restore_frozen_fuel")

    assert "critical" not in conditions["fuel_frozen"]
    assert "on_meeting_start" not in conditions["power_out"]
    assert conditions["fuel_frozen"]["resolution"] == [
        {
            "effect_type": "CLEAR_FLAG",
            "parameters": {"flag_name": "fuel_frozen"},
        },
        {
            "effect_type": "SET_FLAG",
            "parameters": {"flag_name": "fuel_restored"},
        },
    ]
    assert conditions["fuel_frozen"]["on_meeting_start"] == [
        {
            "effect_type": "RESOLVE_ONGOING_CONDITION",
            "parameters": {"flag": "fuel_frozen"},
        },
        {
            "effect_type": "SHOW_MESSAGE",
            "parameters": {"message": _MEETING_RESTORE},
        },
    ]
    assert restore_group["on_complete"] == [
        {
            "effect_type": "RESOLVE_ONGOING_CONDITION",
            "parameters": {"flag": "fuel_frozen"},
        },
        {
            "effect_type": "SHOW_MESSAGE",
            "parameters": {"message": _MANUAL_RESTORE},
        },
    ]
    assert _MEETING_RESTORE != _MANUAL_RESTORE
