from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_MINE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORDS = "先に見てくる"
_UNSAID = "添えた一言は、誰にも言わなかった。"


@pytest.mark.parametrize(
    ("tool_name", "arguments", "summary", "told"),
    [
        (
            "travel_to",
            {"destination": "月"},
            "「行く」で「月」を選んだ",
            "「月」は選べなかった。「行き先」に選べるのは「集会所」「雪の峠道」「北の竪坑の底」。",
        ),
        ("dance", {}, "「dance」を選んだ", "「dance」という行動は無かった。選べるのは"),
    ],
    ids=["misfit", "no_such_tool"],
)
def test_person_reads_that_the_remark_was_not_said(
    tmp_path: Path, tool_name: str, arguments: dict[str, Any], summary: str, told: str
) -> None:
    """run の配線で、ミオが選べない行き先か無いツールを一言とメモを添えて選ぶと、次のプロンプトの行動の行の後に、選べなかったことと一言を誰にも言わなかったことが 1 行で並び、メモは書かれる。言わなかった言葉は、ミオの記録にも残らず、そばのハルにも届かない (#2689、#2694)。"""
    memo = [{"do": "add", "kind": "todo", "text": "峠を見る"}]
    choosing = _ByPerson({"ミオ": [(tool_name, {**arguments, "say_inline": _WORDS, "memo": memo})]})

    _play(_MINE, tmp_path, choosing, rounds=5, resuming=False, turns_at_once=False)

    prompt = choosing.prompts["ミオ"][1]
    lines = [re.sub(r"^- \[[^\]]*\] ", "", line) for line in prompt.splitlines()]
    noticed = next(line for line in lines[lines.index(f"[行動] {summary}") + 1 :] if not line.startswith("  "))
    assert noticed.startswith(told) and noticed.endswith(f"。{_UNSAID}")
    assert "実行しました" not in prompt
    assert _WORDS not in prompt
    assert re.search(r"やること \(1/5 件\):\n.*峠を見る", prompt)
    assert not any(_WORDS in text for text in choosing.prompts["ハル"])
