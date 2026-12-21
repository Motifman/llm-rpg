from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCENARIOS = _REPO_ROOT / "data" / "scenarios"


def _is_real_llm_run_of_the_game_world(profile: dict[str, Any]) -> bool:
    client = profile.get("runtime_config", {}).get("LLM_CLIENT", "stub")
    return profile.get("world") == "game_world" and client != "stub"


_REAL_LLM_PROFILES = {
    path.stem: profile
    for path in sorted((_REPO_ROOT / "data" / "experiment_profiles").glob("*.json"))
    if _is_real_llm_run_of_the_game_world(profile := json.loads(path.read_text(encoding="utf-8")))
}


def _ticks_named_in(node: Any) -> Iterator[int]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "tick_at_least":
                yield value
            else:
                yield from _ticks_named_in(value)
    elif isinstance(node, list):
        for value in node:
            yield from _ticks_named_in(value)


def _last_scheduled_tick(scenario: Path) -> int | None:
    """「この tick になったら」と書かれたうち、いちばん遅い tick。時間で終わる世界の刻限は、これより遅くならない。"""
    return max(_ticks_named_in(yaml.safe_load(scenario.read_text(encoding="utf-8"))), default=None)


def _rounds_missing_before_the_deadline(max_world_ticks: int, scenario: Path) -> int:
    return max(0, (_last_scheduled_tick(scenario) or 0) - max_world_ticks)


class TestRealLlmProfilesReachTheDeadline:
    """実 LLM の profile の巡りの上限が、シナリオの刻限に届くことを保証する。届かないと、時間切れの結末を一度も見られない (#2680)。"""

    @pytest.mark.parametrize("name", _REAL_LLM_PROFILES)
    def test_round_limit_is_not_shorter_than_the_scenario_deadline(self, name: str) -> None:
        """実 LLM の profile の max_world_ticks は、そのシナリオが tick で決めた最後の出来事より短くない。tick で決めた出来事の無いシナリオは、何巡りでもよい。"""
        profile = _REAL_LLM_PROFILES[name]

        assert _rounds_missing_before_the_deadline(profile["max_world_ticks"], _REPO_ROOT / profile["scenario"]) == 0

    def test_real_llm_profiles_are_found(self) -> None:
        """上の試験が見る profile は 1 つ以上ある。"""
        assert _REAL_LLM_PROFILES

    @pytest.mark.parametrize(
        ("scenario", "deadline"),
        [("forbidden_library_v2", 80), ("survival_island_v5_coop", 216), ("mine_village_v2", None)],
    )
    def test_deadline_is_the_last_tick_the_scenario_names(self, scenario: str, deadline: int | None) -> None:
        """刻限は、禁書庫では灯の尽きる 80、無人島では助けの望みが尽きる 216 と読め、時間で終わらない廃坑の山村には無い。"""
        assert _last_scheduled_tick(_SCENARIOS / f"{scenario}.yaml") == deadline

    @pytest.mark.parametrize(("max_world_ticks", "missing"), [(80, 0), (79, 1)])
    def test_one_round_short_of_the_deadline_is_caught(self, max_world_ticks: int, missing: int) -> None:
        """刻限が 80 の禁書庫を 80 巡りで回すのは足り、79 巡りで回すのは 1 巡り足りない。"""
        scenario = _SCENARIOS / "forbidden_library_v2.yaml"

        assert _rounds_missing_before_the_deadline(max_world_ticks, scenario) == missing
