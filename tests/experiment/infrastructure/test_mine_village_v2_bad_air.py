from __future__ import annotations

import re
import shutil
from pathlib import Path

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _WAITS, _ByPerson

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_BEGAN = "息を吸うたびに胸が重くなり、頭がぼんやりしてきた。"
_ENDED = "胸の重さが取れ、息が楽になった。"
_FEELS = "  息苦しさ: 胸が重く、頭がぼんやりする。"
_LIGHTS = [("interact", {"target": "カンテラ", "how": "油を足して灯す"}), ("hold_item", {"item": "カンテラの灯"})]
_TAKES_FUEL = ("interact", {"target": "予備の燃料の木箱", "how": "木箱から燃料の缶を取る"})


def _goes_to(destination: str) -> tuple[str, dict[str, str]]:
    return ("travel_to", {"destination": destination})


def _mine_with_gas_only_at_first(root: Path, haru_at: str, mio_at: str) -> Path:
    """掘り場のガスは始まりに 1 度だけ溜まり、8 tick で抜ける。中層の獣は、掘り場と中層の分岐へ来ない。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    replacements = [
        ("        - chance: 0.08\n", "        - not: { tick_at_least: 3 }\n"),
        (
            "    home: mid_junction\n    territory: [mid_junction, machine_room, gas_chamber, ",
            "    home: machine_room\n    territory: [machine_room, ",
        ),
        *(
            (
                f"    appearance: {look}\n    spawn_spot: north_shaft_head\n",
                f"    appearance: {look}\n    spawn_spot: {at}\n",
            )
            for look, at in (("測量具を背負った年かさの男", haru_at), ("工具袋を腰に下げた若い女の子", mio_at))
        ),
    ]
    for old, new in replacements:
        assert mine.count(old) == 1, old
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _hp(prompt: str) -> int:
    (hp,) = re.findall(r"^  HP: .*?（(\d+)/100）", prompt, re.MULTILINE)
    return int(hp)


def test_breathing_hurts_while_the_gas_lasts_and_six_ticks_more(tmp_path: Path) -> None:
    """ガスのある 8 tick のあいだ掘り場にいたハルとミオは、抜けたあとも 6 tick 痛み、HP は 100 から 86 で止まる。始まりと終わりの文は 1 回ずつ届き、灯りの下ではミオがふらついて見え、終わると見えなくなる。ガスを知らないハルのプロンプトに「ガス」は出ない。"""
    choosing = _ByPerson({"ハル": [*_LIGHTS, _TAKES_FUEL, *[_WAITS] * 2, _TAKES_FUEL]})
    mine = _mine_with_gas_only_at_first(tmp_path, haru_at="gas_chamber", mio_at="gas_chamber")

    _play(mine, tmp_path, choosing, rounds=20, resuming=False, turns_at_once=False)

    haru = choosing.prompts["ハル"]
    last = haru[-1]
    assert _hp(last) == _hp(choosing.prompts["ミオ"][-1]) == 86
    assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
    assert _FEELS in haru[2]
    assert '"ミオ" (息が浅く、足もとがふらついている)' in haru[2]
    assert _FEELS not in last
    assert '  - "ミオ"\n' in next(prompt for prompt in haru if _ENDED in prompt)
    refused = last.index("息が苦しかった。木箱に手を伸ばす前に、引き返すしかなかった。")
    assert refused < last.index("中から燃料の缶を取り出した。")
    assert not any("ガス" in prompt for prompt in haru)


def test_one_breath_costs_six_after_leaving_at_once(tmp_path: Path) -> None:
    """ガスのある掘り場に入ってすぐ出たハルは、出てから 6 tick 痛んで HP 94 で止まる。隣の中層の分岐にいるミオは痛まない。"""
    choosing = _ByPerson({"ハル": [_goes_to("掘り場"), _goes_to("中層の分岐")]})
    mine = _mine_with_gas_only_at_first(tmp_path, haru_at="mid_junction", mio_at="mid_junction")

    _play(mine, tmp_path, choosing, rounds=20, resuming=False, turns_at_once=False)

    last = choosing.prompts["ハル"][-1]
    assert _hp(last) == 94
    assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
    assert all(_hp(prompt) == 100 and _FEELS not in prompt for prompt in choosing.prompts["ミオ"])
