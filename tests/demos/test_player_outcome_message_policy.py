"""終局結果の世界固有文がシナリオ宣言から観測へ届くことを保証する。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCENARIOS = _ROOT / "data" / "scenarios"
_ISLAND_SCENARIOS = (
    "survival_island_v2.json",
    "survival_island_v2_short.json",
    "survival_island_v3_coop.json",
    "survival_island_v4_coop.json",
)


class TestOutcomeMessageDeclaration:
    """島シナリオだけが終局通知で島という舞台を宣言する。"""

    @pytest.mark.parametrize("scenario_name", _ISLAND_SCENARIOS)
    def test_each_island_scenario_declares_stranded_message(
        self,
        scenario_name: str,
    ) -> None:
        """STRANDED を使う島4本は従来の文面をシナリオデータに保持する。"""
        raw = json.loads((_SCENARIOS / scenario_name).read_text(encoding="utf-8"))

        assert raw["metadata"]["player_outcome_messages"]["STRANDED"] == ("{player_name}は島に取り残されたままだ。")
