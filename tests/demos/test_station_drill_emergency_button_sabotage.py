"""station_drill のどの異常も、緊急招集を止めるかどうかを宣言していることを保証する。"""

from __future__ import annotations

import json
from pathlib import Path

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
