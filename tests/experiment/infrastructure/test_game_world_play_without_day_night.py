from __future__ import annotations

import hashlib
import shutil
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

_JA_DEFAULT = Path(__file__).parents[3] / "data" / "scenarios" / "common" / "ja_default.yaml"

_UNDERGROUND_STUDY = """
includes: [common/ja_default.yaml]
introduction:
  title: 地下の書庫
  text: 窓の無い地下の書庫で目を覚ました。
  premises: 外の明るさは分からない。
spots:
  stacks:
    name: 書架の間
    description: 天井まで届く書架が並ぶ部屋。
    atmosphere: { lighting: bright, temperature: normal }
  reading_room:
    name: 閲覧室
    description: 長い机が置かれた部屋。
    atmosphere: { lighting: bright, temperature: normal }
passages:
  arch: { name: 石のアーチ, description: 書架の間と閲覧室を結ぶアーチ。, ends: [stacks, reading_room], travel_ticks: 1 }
characters:
  ren:
    appearance: 眼鏡をかけた若い男
    spawn_spot: stacks
    knows_at_start: [aki]
    known_facts: 書庫の鍵は閲覧室にあると聞いた。
    objective: 書庫から出る。
    being:
      name: レン
  aki:
    appearance: 背の高い女
    spawn_spot: stacks
    knows_at_start: [ren]
    known_facts: 書庫には出口が一つしかない。
    objective: 書庫から出る。
    being:
      name: アキ
outcomes:
  escaped: { name: 脱出, announcement: "{each_person}は書庫から出た。" }
ending:
  ends_when: all_outcomes_decided
time:
  day_night: null
  weather: null
"""


@final
class _MurmuringEveryTurn(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompts: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self.prompts.append(messages[-1]["content"])
            call_id = f"murmur_{len(self.prompts)}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(
                tool_name="speak",
                arguments={"reach": "ふつうの声で話す", "content": "ふむ"},
                call_id=call_id,
            )
        )


def _play_rounds(tmp_path: Path, rounds: int) -> list[str]:
    (tmp_path / "common").mkdir()
    shutil.copy(_JA_DEFAULT, tmp_path / "common" / "ja_default.yaml")
    scenario_path = tmp_path / "underground_study.yaml"
    scenario_path.write_text(_UNDERGROUND_STUDY, encoding="utf-8")
    completion = _MurmuringEveryTurn()
    GameWorldPlay(
        scenario_path=scenario_path,
        scenario=load_scenario(scenario_path),
        scenario_hash=hashlib.sha256(scenario_path.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=completion,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
    ).play()
    return completion.prompts


class TestGameWorldPlayWithoutDayNight:
    """昼夜を宣言しない世界 (day_night: null) を、GameWorldPlay の run の配線が入口で止めずに回し、時刻を何ターン目かで見せることを保証する (#2473)。"""

    def test_world_without_day_night_plays_every_round(self, tmp_path: Path) -> None:
        """昼夜の無い 2 人の世界を 3 巡り回すと、入口で止まらずに 2 人が 3 巡りとも行動を選ぶ。"""
        prompts = _play_rounds(tmp_path, rounds=3)

        assert len(prompts) == 6

    def test_scene_has_no_current_time_line(self, tmp_path: Path) -> None:
        """昼夜の無い世界の【現在地と周囲】には、「現在時刻:」の行も「時刻帯:」の行も出ない。"""
        prompts = _play_rounds(tmp_path, rounds=2)

        assert [("現在時刻:" in prompt, "時刻帯:" in prompt) for prompt in prompts] == [(False, False)] * 4

    def test_recent_events_are_stamped_with_the_turn_counting_from_one(self, tmp_path: Path) -> None:
        """1 巡り目に自分が言ったことも聞いたことも、3 巡り目のプロンプトの【直近の出来事】に「[1 ターン目]」、2 巡り目のことは「[2 ターン目]」の札で並び、「Day 」で始まる何日目の札は出ない。"""
        prompts = _play_rounds(tmp_path, rounds=3)

        third_round = prompts[4:]
        assert ["- [1 ターン目] [行動] あなたは言った: 「ふむ」" in prompt for prompt in third_round] == [True] * 2
        assert ["- [2 ターン目] [行動] あなたは言った: 「ふむ」" in prompt for prompt in third_round] == [True] * 2
        heard = {
            name
            for prompt in third_round
            for name in ("アキ", "レン")
            if f"- [1 ターン目] {name}が「ふむ」と言った。" in prompt
        }
        assert heard == {"アキ", "レン"}
        assert ["Day " in prompt for prompt in prompts] == [False] * 6
