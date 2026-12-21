"""無人島の実 LLM の profile が、比べる廃坑の山村の profile と、書いた違いのほかは同じ設定で動く (#2598)。

設定が黙ってずれると、2 つの run の違いを、シナリオの違いのせいと読めなくなる。
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.run_scenario_experiment import _runtime_config_mapping_from_source

from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings

_PROFILES = Path(__file__).resolve().parents[2] / "data" / "experiment_profiles"
_ISLAND = "game_world_island_v5_v41_thinking_capped"
_MINE = "game_world_mine_v2_v41_thinking_capped"


def _load(name: str) -> dict:
    return json.loads((_PROFILES / f"{name}.json").read_text(encoding="utf-8"))


class TestTheGameWorldIslandProfile:
    """無人島の profile が、廃坑の山村の profile とそろえた設定のまま、区切って回せる run として読まれることを保証する。"""

    def test_runtime_config_differs_from_the_mine_only_in_how_it_stops(self) -> None:
        """無人島の runtime_config は、廃坑の山村のものに PLAY_STOP_AT_ROUND_LIMIT=interrupt を足したものと同じ。"""
        assert _load(_ISLAND)["runtime_config"] == {
            **_load(_MINE)["runtime_config"],
            "PLAY_STOP_AT_ROUND_LIMIT": "interrupt",
        }

    def test_the_game_world_reads_every_key_with_a_real_llm(self) -> None:
        """新しい世界の設定が知らない鍵を 1 つも含まず、LiteLLM を呼び、巡りの上限では中断で止まる設定として読まれる。"""
        source = _load(_ISLAND)

        settings = GameWorldPlaySettings.from_runtime_config(_runtime_config_mapping_from_source(source))

        assert source["world"] == "game_world"
        assert settings.llm_client == "litellm"
        assert settings.stop_at_round_limit == "interrupt"
