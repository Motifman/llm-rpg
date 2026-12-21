"""survival_island_v2_short.json の load + 短縮タイムラインの整合チェック (P1)。

v2 のタイムラインを半分に圧縮した短縮版 (M5 の高速反復用)。個人結果規則だけでなく、
エージェントに渡す物語文 (intro / objective) の
締め切り記述も短縮版に揃っていることを保証する — 揃っていないと「プロンプトは
3 回・8 日と言うのに機構は 2 回・4 日」という不整合でエージェントが誤った締め切りで
計画を立て、時間圧下の目標追求を観測する実験が無効になる。v2 本体を壊していない
ことも合わせて守る。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_SCENARIOS = Path(__file__).resolve().parents[3] / "data" / "scenarios"
_SHORT_PATH = _SCENARIOS / "survival_island_v2_short.json"


@pytest.fixture(scope="module")
def raw() -> dict:
    with open(_SHORT_PATH, encoding="utf-8") as f:
        return json.load(f)


class TestNarrativeTimelineConsistency:
    """物語文 (intro / objective) の締め切り記述が短縮版に揃っている。

    v2 由来の『4日目・6日目・7日目』『計3回』『8日』が残っていると、
    エージェントが誤った締め切りで計画を立てるので、それらが消えて
    短縮版の記述 (2日目・3日目 / 2回 / 4日) になっていることを保証する。
    """

    def test_intro_states_short_timeline(self, raw) -> None:
        intro = raw["metadata"]["llm_public_intro"]
        assert "4日" in intro and "計2回" in intro
        assert "8日" not in intro
        assert "計3回" not in intro

    def test_objective_states_short_rescue_days(self, raw) -> None:
        obj = raw["metadata"]["llm_objective_text"]
        assert "2日目・3日目" in obj
        assert "2 回だけ通る" in obj
        # v2 の 3 回・4/6/7 日目・8 日が残っていないこと。
        assert "4日目・6日目・7日目" not in obj
        assert "3 回だけ通る" not in obj
        assert "8 日を過ぎると" not in obj

    def test_no_stale_v2_rescue_ticks_in_events(self, raw) -> None:
        """救助船到着イベントは短縮 tick (96 / 144) だけ。v2 の 288 / 336 は無い。"""
        arrive_ticks = []
        for ev in raw["scenario_events"]:
            if str(ev.get("id", "")).startswith("rescue_ship_") and "arrive" in ev["id"]:
                for cond in ev["conditions"]:
                    if cond.get("condition_type") == "TICK_AT_LEAST":
                        arrive_ticks.append(cond["tick"])
        assert sorted(arrive_ticks) == [96, 144]
