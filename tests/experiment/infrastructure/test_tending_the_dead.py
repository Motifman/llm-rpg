from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path
from typing import Any, final

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_DEAD = re.compile(r'^  - "(.+)" \(死亡している\)', re.MULTILINE)


@final
class _TendsTheDead(ActionChoosingCompletion):
    """死んだ人が見えた人は、その人を 1 度だけ介抱する。ほかは待つ。届いたプロンプトを、介抱した人ごとに残す。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompts_after_tending: dict[str, str] = {}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        me, prompt = messages[0]["content"], messages[-1]["content"]
        dead = _DEAD.search(prompt)
        with self._lock:
            tends = dead is not None and me not in self.prompts_after_tending
            if dead is not None:
                self.prompts_after_tending[me] = prompt
        call = (
            ToolCallReply("tend_to_player", {"target": dead.group(1)}, call_id="call")
            if tends and dead is not None
            else ToolCallReply("wait", {}, call_id="call")
        )
        return ActionChoosingReply(tool_call=call)


def _where_someone_dies(root: Path, scenario: str, person: str, start: str) -> Path:
    """全員が ``start`` から始まり、時刻 1 に ``person`` が亡くなる写し。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    written = (_SCENARIOS / scenario).read_text(encoding="utf-8")
    written = re.sub(r"spawn_spot: \w+", f"spawn_spot: {start}", written)
    assert written.count("\nhappenings:\n") == 1
    death = (
        "  someone_dies:\n    condition: { tick_at_least: 1 }\n    once: true\n"
        f"    effect: {{ kill: {{ who: {{ named: {person} }} }} }}\n"
    )
    path = root / scenario
    path.write_text(written.replace("\nhappenings:\n", f"\nhappenings:\n{death}"), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("scenario", "person", "start", "told"),
    [
        ("mine_village_v2.yaml", "haru", "assembly_hall", "その人は、もう息をしていなかった。"),
        ("survival_island_v5_coop.yaml", "ada", "shipwreck_beach", "その人は、もう息をしていなかった。"),
        ("forbidden_library_v2.yaml", "kaito", "entrance_hall", "その人は、もう息をしていなかった。"),
        ("station_drill_v2.yaml", "mori", "hall", "今は、それはできなかった。"),
    ],
    ids=["mine_village", "survival_island", "forbidden_library", "station_drill"],
)
def test_tending_the_dead_is_refused_without_saying_they_are_still_up(
    tmp_path: Path, scenario: str, person: str, start: str, told: str
) -> None:
    """亡くなった人を介抱すると、介抱のある 3 本では「もう息をしていなかった」、介抱の無い観測所では段階の文で断られる。どれも「倒れていなかった」とは言わず、相手は死亡しているまま。"""
    choosing = _TendsTheDead()

    _play(_where_someone_dies(tmp_path, scenario, person, start), tmp_path, choosing, rounds=6, resuming=False)

    assert choosing.prompts_after_tending
    for prompt in choosing.prompts_after_tending.values():
        assert told in prompt
        assert "倒れていなかった" not in prompt
        assert _DEAD.search(prompt) is not None
