from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_TAKE = "倒れた相手の持ち物を奪う"
_TOOK = "倒れた相手から持ち物を奪った。"
_SAYO, _MIO = "綿入れを着込んだ若い娘", "工具袋を腰に下げた若い女の子"
_FALLEN, _DEAD = '"サヨ" (倒れて動かない)', '"サヨ" (死亡している)'


@final
class _GenRobsSayo(_ByPerson):
    """ゲンはサヨを殴り倒し、サヨが ``_FALLEN``、``_DEAD`` と見えた順に 1 品ずつ奪う。ほかの人は待つ。"""

    def __init__(self) -> None:
        super().__init__({"ゲン": [("interact", {"target": "サヨ", "how": "殴りかかる"})]})
        self._waiting_for = [(_FALLEN, "カンテラの油"), (_DEAD, "カンテラ")]

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if "あなたはゲン" in messages[0]["content"] and self._waiting_for:
            seen, item = self._waiting_for[0]
            if seen in messages[-1]["content"]:
                del self._waiting_for[0]
                take: dict[str, Any] = {"target": "サヨ", "how": _TAKE, "details": {"item": item}}
                self._moves["ゲン"] = [("interact", take)]
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


def _mine_where_one_blow_fells_sayo(root: Path) -> Path:
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    for old, new in (
        (f"    appearance: {_SAYO}\n", f"    appearance: {_SAYO}\n    max_hp: 10\n"),
        (
            f"    appearance: {_MIO}\n    spawn_spot: north_shaft_head\n",
            f"    appearance: {_MIO}\n    spawn_spot: south_adit_mouth\n",
        ),
    ):
        assert mine.count(old) == 1
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _operations_on(person: str, prompt: str) -> str:
    (line,) = re.findall(rf'^"{person}": (.+)$', prompt, re.MULTILINE)
    return str(line)


def test_gen_takes_from_sayo_both_while_she_is_down_and_after_she_died(tmp_path: Path) -> None:
    """廃坑の山村で、奪う操作は、立っているサヨとミオには出ず、サヨが倒れているあいだも亡くなったあとも出る。どちらのときも選んだ品がゲンの手に入り、見ていたミオに伝わる (#2650)。"""
    choosing = _GenRobsSayo()

    _play(_mine_where_one_blow_fells_sayo(tmp_path), tmp_path, choosing, rounds=40, resuming=False, turns_at_once=False)

    standing, *later = choosing.prompts["ゲン"]
    fallen = next(prompt for prompt in later if _FALLEN in prompt)
    dead = next(prompt for prompt in later if _DEAD in prompt)
    assert _TAKE not in _operations_on("サヨ", standing)
    for prompt in (fallen, dead):
        assert _TAKE in _operations_on("サヨ", prompt)
        assert _TAKE not in _operations_on(_MIO, prompt)
    last = later[-1]
    assert last.count(_TOOK) == 2
    assert "カンテラの油を手に入れた。" in last and "カンテラを手に入れた。" in last
    assert f"{_DEAD} 持ち物: カンテラの油、カンテラの油" in last
    assert choosing.prompts["ミオ"][-1].count(f"が倒れた{_SAYO}の荷を探っている。") == 2
