"""run の配線 (GameWorldPlay) を本番の部品で組んだとき、空腹の無い世界では空腹の行が誰のプロンプトにも出ず、止めて続きから回しても同じで、空腹のある世界では今までどおり進むことを保証する (#2628)。"""

from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"


class _KeepingBodies(MurmuringActionChoosing):
    """つぶやき続け、プロンプトの身体の状態の行を、届いた順に残す。"""

    def __init__(self) -> None:
        super().__init__()
        self.bodies: list[list[str]] = []
        self._lock = threading.Lock()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self.bodies.append(re.findall(r"^  (?:HP|空腹|疲労): .*", messages[-1]["content"], re.M))
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)

    def names(self) -> set[tuple[str, ...]]:
        return {tuple(line.split(":")[0].strip() for line in body) for body in self.bodies}


def _play(name: str, files: Path, choosing: _KeepingBodies, rounds: int, *, resuming: bool) -> None:
    scenario = _SCENARIOS / f"{name}.yaml"
    GameWorldPlay(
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
        world_path=files / "world.sqlite",
        beings_path=files / "beings.sqlite",
        resuming=resuming,
        turns_at_once=False,
    ).play()


@pytest.mark.parametrize("name", ["station_drill_v2", "forbidden_library_v2"])
def test_world_without_hunger_shows_no_hunger_line_even_after_resuming(name: str, tmp_path: Path) -> None:
    """観測所と禁書庫を 2 巡りで止めて続きから 2 巡り回すと、どちらの run の全員のプロンプトでも、身体の状態の行は HP と疲労だけになる。"""
    stopped, resumed = _KeepingBodies(), _KeepingBodies()

    _play(name, tmp_path, stopped, rounds=2, resuming=False)
    _play(name, tmp_path, resumed, rounds=2, resuming=True)

    assert (stopped.names(), resumed.names()) == ({("HP", "疲労")}, {("HP", "疲労")})


@pytest.mark.parametrize("name", ["mine_village_v2", "survival_island_v5_coop"])
def test_world_with_hunger_keeps_showing_it_grow_across_a_resume(name: str, tmp_path: Path) -> None:
    """廃坑の山村と無人島を 2 巡りで止めて続きから 2 巡り回すと、空腹の行が HP と疲労のあいだに出て、4 巡り目には 3 まで進んでいる。"""
    stopped, resumed = _KeepingBodies(), _KeepingBodies()

    _play(name, tmp_path, stopped, rounds=2, resuming=False)
    _play(name, tmp_path, resumed, rounds=2, resuming=True)

    assert (stopped.names(), resumed.names()) == ({("HP", "空腹", "疲労")}, {("HP", "空腹", "疲労")})
    assert resumed.bodies[-1][1] == "  空腹: 問題なし（3/100）、前回 +1"
