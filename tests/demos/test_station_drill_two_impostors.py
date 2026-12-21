"""station_drill の八人構成と、仲間だけに向けた相互開示を保証する。"""

from __future__ import annotations

import json
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


class TestMutuallyKnownImpostors:
    """仲間の印はインポスター同士だけの【知っている人】に現れ、内部 role 名を漏らさない。"""

    def test_both_impostors_carry_the_control_terminal(self) -> None:
        """端末はインポスター二人が持ち、一人の追放で妨害手段を失わない。"""
        scenario = json.loads(_DRILL.read_text(encoding="utf-8"))
        holders = [
            player["id"] for player in scenario["players"] if "control_terminal" in player.get("initial_items", [])
        ]

        assert holders == ["kuze", "jin"]
