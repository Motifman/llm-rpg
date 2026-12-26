from __future__ import annotations

import hashlib
import re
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
_NEXT = {
    "北の竪坑口": "集会所",
    "集会所": "廃村の広場",
    "南の横坑口": "鉱山会社の事務所",
    "鉱山会社の事務所": "井戸",
}
_HERE = re.compile(r"^現在地: (?P<place>\S+)", re.MULTILINE)


@final
class _WalkingOn(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompts: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        prompt = messages[-1]["content"]
        here = _HERE.search(prompt)
        assert here is not None
        with self._lock:
            self.prompts.append(prompt)
            call_id = f"walk_{len(self.prompts)}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(
                tool_name="travel_to",
                arguments={"destination": _NEXT.get(here.group("place"), "廃村の広場")},
                call_id=call_id,
            )
        )


def _play(choosing: _WalkingOn, *, rounds: int, folder: Path | None = None, resuming: bool = False) -> None:
    files = {} if folder is None else {"world_path": folder / "world.sqlite", "beings_path": folder / "beings.sqlite"}
    GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
        resuming=resuming,
        **files,
    ).play()


def _walked(prompt: str) -> str | None:
    found = re.search(r"^歩いた道:\n((?:  .+\n?)+)", prompt, re.MULTILINE)
    return None if found is None else found.group(1).rstrip("\n")


class TestGameWorldPlayShowsWalkedRoutes:
    """GameWorldPlay の run の配線で、歩いた人のプロンプトに「歩いた道」が出て、止めて再開してもその前に歩いた道が出ることを保証する (#2752)。"""

    def test_people_who_walked_two_places_see_the_way_back(self) -> None:
        """廃坑の山村 v2 で、北の竪坑口から集会所、廃村の広場へ歩くと、3 巡り目の広場のプロンプトに「廃村の広場 - 集会所 - 北の竪坑口」が出る。1 巡り目にはまだ出ない。"""
        choosing = _WalkingOn()

        _play(choosing, rounds=3)

        first, third = choosing.prompts[:4], choosing.prompts[8:12]
        assert [_walked(prompt) for prompt in first] == [None] * 4
        at_square = [prompt for prompt in third if "現在地: 廃村の広場" in prompt]
        assert len(at_square) == 2
        assert [_walked(prompt) for prompt in at_square] == ["  廃村の広場 - 集会所 - 北の竪坑口"] * 2

    def test_routes_walked_before_stopping_are_shown_after_resuming(self, tmp_path: Path) -> None:
        """2 巡りで止めた run を同じファイルから再開すると、再開して最初の巡りの広場のプロンプトに、止める前に歩いた「集会所 - 北の竪坑口」も出る。"""
        _play(_WalkingOn(), rounds=2, folder=tmp_path)
        resumed = _WalkingOn()

        _play(resumed, rounds=1, folder=tmp_path, resuming=True)

        at_square = [prompt for prompt in resumed.prompts if "現在地: 廃村の広場" in prompt]
        assert len(at_square) == 2
        assert [_walked(prompt) for prompt in at_square] == ["  廃村の広場 - 集会所 - 北の竪坑口"] * 2
