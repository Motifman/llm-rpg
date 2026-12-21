from __future__ import annotations

import hashlib
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldPlayResult, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU = "ハル"
_MIO = "ミオ"
_RULES = "  hunger: { starvation_damage: 1 }\n"
_SHAFT_HEAD = (
    "    atmosphere: { lighting: bright, outdoor: true, temperature: cold,"
    " ambient_sound: 竪坑の底から吹き上がる冷たい風の音 }\n"
)
_CARVED_ROCK = """\
    objects:
      carved_rock:
        name: 碑の岩
        description: 文字の刻まれた大きな岩。
        interactions:
          push:
            display_label: 岩を押す
            duration: 3
            precondition: { all_of: [], failure_text: うまくいかなかった。 }
            effect: no_effect
            success_text: 岩を押し続けた。
            perceived_as: { witness: { clear: "{actor}が岩を押している。" }, sound: null }
          read:
            display_label: 碑を読む
            duration: 3
            exertion: does_not_use_body
            precondition: { all_of: [], failure_text: うまくいかなかった。 }
            effect: no_effect
            success_text: 碑の文字を読んだ。
            perceived_as: { witness: { clear: "{actor}が碑を読んでいる。" }, sound: null }
"""
_PUSHES = ("interact", {"target": "碑の岩", "how": "岩を押す"})
_READS = ("interact", {"target": "碑の岩", "how": "碑を読む"})
_WALKS = ("travel_to", {"destination": "雪の峠道"})
_WAITS = ("wait", {})
_AT_THE_LIMIT = "  → 疲労が限界。体を使う行動ができない。体を使わずにいれば、少しずつ戻る。"


@final
class _HaruFollowsMoves(ActionChoosingCompletion):
    """ハルは書かれた手を順に選び、尽きたら待つ。ほかの人は待つ。ハルと、そばのミオに届いたプロンプトを残す。"""

    def __init__(self, *moves: tuple[str, dict[str, str]]) -> None:
        self._moves = list(moves)
        self.prompts: list[str] = []
        self.prompts_of_mio: list[str] = []
        self._calls = 0

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        self._calls += 1
        tool_name, arguments = _WAITS
        if f"あなたは{_HARU}" in messages[0]["content"]:
            self.prompts.append(messages[-1]["content"])
            if self._moves:
                tool_name, arguments = self._moves.pop(0)
        elif f"あなたは{_MIO}" in messages[0]["content"]:
            self.prompts_of_mio.append(messages[-1]["content"])
        return ActionChoosingReply(
            tool_call=ToolCallReply(tool_name=tool_name, arguments=dict(arguments), call_id=f"call_{self._calls}")
        )

    def fatigue_shown(self) -> list[int]:
        return [int(re.findall(r"^  疲労: .*（(\d+)/100）", prompt, re.M)[-1]) for prompt in self.prompts]

    def ticks_passed_by_hunger(self) -> list[int]:
        return [int(re.findall(r"^  空腹: .*（(\d+)/100）", prompt, re.M)[-1]) for prompt in self.prompts]


def _play(root: Path, choosing: _HaruFollowsMoves, rounds: int, per_exertion: int) -> GameWorldPlayResult:
    shutil.copytree(_SCENARIOS / "common", root / "common")
    text = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    for old, new in (
        (_RULES, f"{_RULES}  fatigue: {{ per_exertion: {per_exertion} }}\n"),
        (_SHAFT_HEAD, _SHAFT_HEAD + _CARVED_ROCK),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    scenario = root / "mine_with_carved_rock.yaml"
    scenario.write_text(text, encoding="utf-8")
    return GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
        turns_at_once=False,
    ).play()


class TestGameWorldPlayRestTakesOffFatigue:
    """GameWorldPlay の run の配線で、体を使わずに過ごした 1 tick ごとに疲れが 1 取れ、その量が本人の身体の状態に出ることを保証する (#2615)。"""

    def test_fatigue_goes_while_reading_but_not_while_pushing(self, tmp_path: Path) -> None:
        """疲れ 0 のハルが、1 回で 10 疲れる「岩を押す」に 3 tick 掛けると次の手番は 10、体を使わない「碑を読む」に 3 tick 掛けるとその次は 7 になる。"""
        choosing = _HaruFollowsMoves(_PUSHES, _READS)

        _play(tmp_path, choosing, rounds=8, per_exertion=10)

        assert choosing.fatigue_shown()[:3] == [0, 10, 7]

    def test_fatigue_goes_while_waiting_but_not_while_walking(self, tmp_path: Path) -> None:
        """2 tick の道を歩いて着いたハルの疲れは 10 のままで、着いた先で待つと、過ぎた tick の数 (空腹が 1 tick に 1 増える) だけ減る。"""
        choosing = _HaruFollowsMoves(_WALKS)

        _play(tmp_path, choosing, rounds=8, per_exertion=10)

        assert choosing.ticks_passed_by_hunger()[:3] == [0, 2, 6]
        assert choosing.fatigue_shown()[:3] == [0, 10, 6]

    def test_person_at_the_limit_is_told_how_to_recover_and_acts_again_once_below_it(self, tmp_path: Path) -> None:
        """1 回で 100 疲れる世界で岩を押したハルは、休めば戻るという一言を読み、続けて押すのを断られる。断られて 1 tick 過ぎると、疲れは 99 で一言は消え、また岩を押せて 100 に戻る。"""
        choosing = _HaruFollowsMoves(_PUSHES, _PUSHES, _PUSHES)

        result = _play(tmp_path, choosing, rounds=9, per_exertion=100)

        assert choosing.fatigue_shown()[:4] == [0, 100, 99, 100]
        assert [_AT_THE_LIMIT in prompt for prompt in choosing.prompts[:4]] == [False, True, False, True]
        assert list(result.refused_actions.values()) == [1]

    def test_person_at_the_limit_is_not_seen_as_unable_to_move_while_pushing(self, tmp_path: Path) -> None:
        """限界の疲れで岩を押しているハルは、そばのミオに、疲れ切ってふらついていると見え、動けないとは見えない。"""
        choosing = _HaruFollowsMoves(_PUSHES)

        _play(tmp_path, choosing, rounds=2, per_exertion=100)

        _, while_pushing = choosing.prompts_of_mio
        looks = [line for line in while_pushing.splitlines() if line.startswith('  - "ハル"')]
        assert "ハルが岩を押している。" in while_pushing
        assert looks == ['  - "ハル" (限界。疲れ切って足元がふらついている)']
