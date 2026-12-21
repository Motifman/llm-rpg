"""異常中の緊急招集と、遺体報告・隔壁の例外を保証する。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_rpg_world.infrastructure.scenario.scenario_loader import (
    ScenarioLoader,
    ScenarioLoadError,
)

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


def test_every_condition_explicitly_declares_whether_it_blocks_the_button() -> None:
    """異常追加時の記入漏れを既定値へ縮退させず、三条件の意図を宣言で読める。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    declarations = {entry["flag"]: entry["blocks_emergency_button"] for entry in raw["ongoing_conditions"]}

    assert declarations == {
        "power_out": True,
        "fuel_frozen": True,
        "bulkhead_sealed": False,
    }


def test_missing_button_blocking_declaration_is_rejected() -> None:
    """blocks_emergency_button を省略した異常は、効いたつもりになる前に拒否する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    del raw["ongoing_conditions"][0]["blocks_emergency_button"]

    with pytest.raises(
        ScenarioLoadError,
        match=r"ongoing_conditions\[0\].*blocks_emergency_button",
    ):
        ScenarioLoader().load_from_dict(raw)


def test_non_boolean_button_blocking_declaration_is_rejected() -> None:
    """blocks_emergency_button の未知表現を真偽へ暗黙変換せず拒否する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    raw["ongoing_conditions"][0]["blocks_emergency_button"] = "false"

    with pytest.raises(
        ScenarioLoadError,
        match=r"ongoing_conditions\[0\].*blocks_emergency_button",
    ):
        ScenarioLoader().load_from_dict(raw)
