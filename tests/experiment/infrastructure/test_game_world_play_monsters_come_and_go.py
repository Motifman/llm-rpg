"""run の配線 (GameWorldPlay) を本番の部品で組んだとき、present_while を書いた獣が夜だけ沼に現れ、そのことが次のプロンプトに届き、止めて続きから回しても同じように現れ、去ることを保証する (#2602)。"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.swamp_at_night import swamp_at_night

_SNAKE_LINE = '"大蛇" (健康、'


class _PromptsOfHaru(MurmuringActionChoosing):
    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[str] = []
        self._lock = threading.Lock()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if "沼の様子を見に来た。" in messages[0]["content"]:
            with self._lock:
                self.prompts.append(messages[-1]["content"])
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


def _play(scenario: Path, files: Path, murmurs: _PromptsOfHaru, rounds: int, *, resuming: bool) -> None:
    GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=murmurs,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
        world_path=files / "world.sqlite",
        beings_path=files / "beings.sqlite",
        resuming=resuming,
    ).play()


def test_snake_comes_at_night_and_goes_in_the_morning_across_a_resume(tmp_path: Path) -> None:
    """夜 (tick 2-4) の途中の 3 巡りで止めて続きから 4 巡り回すと、沼のハルのプロンプトに大蛇の行があるのは tick 2・3・4 の 3 回だけで、湧いた文は tick 2 の、消えた文は tick 5 のプロンプトに初めて出る。"""
    scenario = swamp_at_night(tmp_path)
    murmurs = _PromptsOfHaru()

    _play(scenario, tmp_path, murmurs, rounds=3, resuming=False)
    _play(scenario, tmp_path, murmurs, rounds=4, resuming=True)

    assert [_SNAKE_LINE in prompt for prompt in murmurs.prompts] == [False, False, True, True, True, False, False]
    came = [tick for tick, prompt in enumerate(murmurs.prompts) if "] 大蛇が姿を現した。" in prompt]
    gone = [tick for tick, prompt in enumerate(murmurs.prompts) if "] 大蛇の姿が見えなくなった。" in prompt]
    assert (came[0], gone[0]) == (2, 5)
