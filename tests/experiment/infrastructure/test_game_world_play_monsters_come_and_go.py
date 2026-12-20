"""run の配線 (GameWorldPlay) を本番の部品で組んだとき、present_while を書いた獣が夜だけ沼に現れ、そのことが次のプロンプトに届き、止めて続きから回しても同じように現れ、去ることを保証する (#2602)。"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply, ToolCallReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.swamp_at_night import SWAMP_AT_NIGHT, swamp_at_night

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


class _MioAtThePanel(MurmuringActionChoosing):
    """ミオは ``doing`` に書いた回数目の手番で配電盤を操作し、ほかの手番はつぶやく。ハルに届いたプロンプトを残す。"""

    def __init__(self, doing: dict[int, str]) -> None:
        super().__init__()
        self.prompts: list[str] = []
        self._doing = doing
        self._turns_of_mio = 0
        self._lock = threading.Lock()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            if "沼の様子を見に来た。" in messages[0]["content"]:
                self.prompts.append(messages[-1]["content"])
            else:
                self._turns_of_mio += 1
                if how := self._doing.get(self._turns_of_mio):
                    arguments = {"target": "配電盤", "how": how}
                    return ActionChoosingReply(tool_call=ToolCallReply("interact", arguments, call_id=how))
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


_BLACKOUT_AT_THE_SWAMP = (
    SWAMP_AT_NIGHT.replace("time_of_day_is: night", "flag_is_raised: blackout")
    .replace(
        "葦の茂る浅い沼。\n    atmosphere: { lighting: bright }", "葦の茂る浅い沼。\n    atmosphere: { lighting: dark }"
    )
    .replace(
        "沼につながる砂の岸辺。\n",
        """沼につながる砂の岸辺。
    objects:
      panel:
        name: 配電盤
        description: 沼の灯りの配電盤。
        interactions:
          restore:
            display_label: 配電を復旧する
            precondition: { all_of: [], failure_text: 動かなかった。 }
            effect:
              sequence:
                steps:
                  - change_atmosphere: { spot: swamp, lighting: bright }
                  - lower_flag: blackout
            success_text: 沼の灯りが戻った。
            perceived_as: { witness: { clear: "{actor}が配電盤を操作した。" }, sound: null }
          light_up:
            display_label: 灯りだけをつける
            precondition: { all_of: [], failure_text: 動かなかった。 }
            effect: { change_atmosphere: { spot: swamp, lighting: bright } }
            success_text: 沼に灯りがついた。
            perceived_as: { witness: { clear: "{actor}が配電盤を操作した。" }, sound: null }
""",
    )
    + """flags:
  blackout: { initially_raised: true }
"""
)


def _play(
    scenario: Path,
    files: Path,
    murmurs: ActionChoosingCompletion,
    rounds: int,
    *,
    resuming: bool,
    turns_at_once: bool = True,
) -> None:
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
        turns_at_once=turns_at_once,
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


@pytest.mark.parametrize("turns_at_once", [True, False], ids=["at_once", "one_by_one"])
@pytest.mark.parametrize(
    ("doing", "told"),
    [
        ({3: "配電を復旧する"}, "暗がりから、何かの気配が消えた。"),
        ({2: "灯りだけをつける", 4: "配電を復旧する"}, "大蛇の姿が見えなくなった。"),
    ],
    ids=["light_and_condition_by_one_act", "seen_in_the_light_first"],
)
def test_snake_is_named_on_going_only_if_it_was_seen_in_the_light(
    tmp_path: Path, turns_at_once: bool, doing: dict[int, str], told: str
) -> None:
    """停電の暗い沼にいる大蛇は、岸辺のミオが 1 つの操作で灯りを戻して停電も終わらせると、ハルに名前を一度も知られずに消える。先に灯りだけがつき、明るい所で見えていれば、名前で消えたと届く。並べて考えても、1 人ずつ考えても同じ。"""
    haru = _MioAtThePanel(doing)

    _play(
        swamp_at_night(tmp_path, _BLACKOUT_AT_THE_SWAMP),
        tmp_path,
        haru,
        rounds=6,
        resuming=False,
        turns_at_once=turns_at_once,
    )

    last = haru.prompts[-1]
    assert "] 暗闇から何かに襲われた。" in last
    assert f"] {told}" in last
    assert any("大蛇" in prompt for prompt in haru.prompts) == ("大蛇" in told)
