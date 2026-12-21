"""死亡した担当者が、生者へ混ざらずに作業を続ける挙動を保証する。"""

from __future__ import annotations

import json
from pathlib import Path

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


def test_restore_power_explicitly_requires_a_living_actor() -> None:
    """主配電盤の復旧操作は既定値に頼らず、生者だけが使えると宣言する。"""
    raw = json.loads(_SCENARIO.read_text(encoding="utf-8"))
    restore_power = next(
        interaction
        for spot in raw["spots"]
        for obj in spot.get("interior", {}).get("objects", [])
        for interaction in obj.get("interactions", [])
        if interaction.get("action_name") == "restore_power"
    )

    assert restore_power["allowed_actor_planes"] == ["LIVING"]
