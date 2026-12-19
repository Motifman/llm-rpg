from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_FLAME_LINE = (
    '  - "カンテラの灯" — カンテラに灯した火。手に持っているあいだ辺りを照らす。油が尽きれば消える。'
    " (まだ十分に燃えている)"
)
_REFUSED = "カンテラにはまだ灯が残っていて、油を足せなかった。"


@final
class _LightingTheLamp(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompts: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self.prompts.append(messages[-1]["content"])
            call_id = f"light_{len(self.prompts)}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(
                tool_name="interact",
                arguments={"target": "カンテラ", "how": "油を足して灯す"},
                call_id=call_id,
            )
        )


class TestGameWorldPlayShowsLightsLeftToLast:
    """GameWorldPlay の run の配線で、灯したカンテラの灯の残りがプロンプトの持ち物の行に出て、灯があるうちに油を足すと断られた理由が届くことを保証する (#2457)。"""

    def test_lit_flame_shows_what_is_left_and_lighting_again_is_refused(self) -> None:
        """廃坑の山村 v2 で全員が毎巡り「油を足して灯す」を選ぶと、2 巡り目のどのプロンプトの持ち物にも灯の行が「(まだ十分に燃えている)」つきで並び、3 巡り目のどのプロンプトにも 2 巡り目に断られた理由が届く。"""
        completion = _LightingTheLamp()
        GameWorldPlay(
            scenario_path=_MINE_VILLAGE_V2,
            scenario=load_scenario(_MINE_VILLAGE_V2),
            scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
            settings=GameWorldPlaySettings(),
            writers=GameWorldWriters(
                action_choosing=completion,
                episode_writer=ScriptedEpisodeWriter(),
                backstory_writer=ScriptedBackstoryWriter(),
            ),
            round_limit=4,
        ).play()

        first, second, third = completion.prompts[:4], completion.prompts[4:8], completion.prompts[8:12]
        assert [_FLAME_LINE in prompt for prompt in first] == [False] * 4
        assert [_FLAME_LINE in prompt for prompt in second] == [True] * 4
        assert [_REFUSED in prompt for prompt in third] == [True] * 4
