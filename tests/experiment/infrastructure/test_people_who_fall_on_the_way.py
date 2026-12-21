"""run の配線 (GameWorldPlay) で、移動の途中で倒れた人が、歩いていた区間の出発点に横たわり、目的地へ着かないことを保証する (#2687)。"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, final

import pytest

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson
from tests.support.survival_island_play import CLEAR_ALL_ALONG, Standing, play_island, walk, write_arranged_island

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU, _GEN = "測量具を背負った年かさの男", "煤けた坑夫の上着を着た初老の男"
_FALLEN = "倒れて動かない"
_FELL = "が倒れ、動かなくなった。"
_DIED_AT_ONCE = "が倒れ、そのまま息絶えた。"
_TO_THE_PASS = ("travel_to", {"destination": "雪の峠道"})
_ONE_TICK_AFTER_LEAVING = """\
happenings:
  strikes_haru:
    condition: { tick_at_least: 1 }
    once: true
    effect: EFFECT

"""


@final
class _MioTendsHaru(_ByPerson):
    """ハルは雪の峠道へ歩き出す。ミオは、倒れたハルが見えたら一度だけ介抱する。ほかの人は待つ。"""

    def __init__(self, *, tends: bool = True) -> None:
        super().__init__({"ハル": [_TO_THE_PASS]})
        self._tends = tends

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self._tends and "あなたはミオ" in messages[0]["content"] and _FALLEN in messages[-1]["content"]:
            self._tends = False
            self._moves["ミオ"] = [("tend_to_player", {"target": "ハル"})]
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


def _mine(root: Path, *changes: tuple[str, str]) -> Path:
    """ハルとミオが北の竪坑口に、ゲンが 5 tick 先の雪の峠道にいる廃坑の山村。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    for old, new in (
        (
            "ends: [north_shaft_head, snow_pass], travel_ticks: 2",
            "ends: [north_shaft_head, snow_pass], travel_ticks: 5",
        ),
        ("ends: [snow_pass, village_square], travel_ticks: 2", "ends: [snow_pass, village_square], travel_ticks: 9"),
        (f"{_GEN}\n    spawn_spot: south_adit_mouth\n", f"{_GEN}\n    spawn_spot: snow_pass\n"),
        *changes,
    ):
        assert mine.count(old) == 1, old
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _happening(effect: str) -> tuple[str, str]:
    return ("happenings:\n", _ONE_TICK_AFTER_LEAVING.replace("EFFECT", effect))


def _frail(hp: int) -> tuple[str, str]:
    return (f"    appearance: {_HARU}\n", f"    appearance: {_HARU}\n    max_hp: {hp}\n")


_STARVES = (_frail(1), ("hunger: { starvation_damage: 1 }", "hunger: { starvation_damage: 1, per_tick: 100 }"))
_SUFFERS = (
    _frail(1),
    _happening("{ add_status_effect: { who: { named: haru }, status_effect: bad_air, ticks: 9 } }"),
)
_IS_HURT = (_happening("{ damage: { who: { named: haru }, amount: 100 } }"),)
_IS_KILLED = (_happening("{ kill: { who: { named: haru } } }"),)


@pytest.mark.parametrize(
    ("changes", "seen_as", "text"),
    [
        pytest.param(_STARVES, _FALLEN, _FELL, id="starving"),
        pytest.param(_SUFFERS, _FALLEN, _FELL, id="status_effect"),
        pytest.param(_IS_HURT, _FALLEN, _FELL, id="happening"),
        pytest.param(_IS_KILLED, "死亡している", _DIED_AT_ONCE, id="killed_on_the_spot"),
    ],
)
def test_person_who_falls_on_the_way_lies_where_they_set_off_in_the_mine(
    tmp_path: Path, changes: tuple[tuple[str, str], ...], seen_as: str, text: str
) -> None:
    """廃坑の山村で、雪の峠道へ 5 tick の道を歩き出したハルが、飢え・状態の痛手・出来事の痛手・即死のどれで倒れても、体は北の竪坑口のミオから見え、倒れた文もミオに 1 回届く。着くはずの巡りを過ぎても、峠道のゲンには姿も文も届かず、ミオに「やってきた」文も届かない。"""
    choosing = _MioTendsHaru(tends=False)

    _play(_mine(tmp_path, *changes), tmp_path, choosing, rounds=8, resuming=False, turns_at_once=False)

    at_the_start, at_the_end = choosing.prompts["ミオ"][-1], choosing.prompts["ゲン"][-1]
    assert f'"ハル" ({seen_as})' in at_the_start
    assert at_the_start.count(f"ハル{text}") == 1
    assert "にやってきた。" not in at_the_start
    assert _HARU not in at_the_end and text not in at_the_end


def test_tended_person_wakes_where_they_set_off_and_can_act_at_once(tmp_path: Path) -> None:
    """途中で倒れたハルをミオが介抱すると、ハルは北の竪坑口で目を覚まし、そこの場面が見える。歩いている途中の扱いは残らず、すぐに手番が来る。選び直さない限り峠道へは進まない。"""
    choosing = _MioTendsHaru()

    _play(_mine(tmp_path, *_IS_HURT), tmp_path, choosing, rounds=12, resuming=False, turns_at_once=False)

    _, woken, *_, last = choosing.prompts["ハル"]
    for prompt in (woken, last):
        assert "現在地: 北の竪坑口" in prompt
        assert "向かっている" not in prompt
        assert "に着いた。" not in prompt
    assert "目が覚めた。" in woken


def test_run_stopped_after_the_fall_keeps_the_body_where_it_lay(tmp_path: Path) -> None:
    """ハルが倒れたあとの 3 巡りで止め、続きから 8 巡り回しても、体は北の竪坑口に倒れたまま見え、峠道のゲンには届かない。"""
    mine = _mine(tmp_path, *_IS_HURT)
    _play(mine, tmp_path, _MioTendsHaru(tends=False), rounds=3, resuming=False, turns_at_once=False)
    resumed = _MioTendsHaru(tends=False)

    _play(mine, tmp_path, resumed, rounds=8, resuming=True, turns_at_once=False)

    assert f'"ハル" ({_FALLEN})' in resumed.prompts["ミオ"][-1]
    assert _HARU not in resumed.prompts["ゲン"][-1]


def test_person_who_arrives_and_falls_at_the_same_tick_lies_at_the_destination(tmp_path: Path) -> None:
    """峠道まで 1 tick の道で、着いた tick に飢えて倒れると、体は峠道にあり、ゲンには、やってきた文と倒れた文がこの順に届く。"""
    choosing = _MioTendsHaru(tends=False)
    next_door = _mine(tmp_path, *_STARVES)
    next_door.write_text(next_door.read_text("utf-8").replace("travel_ticks: 5", "travel_ticks: 1"), encoding="utf-8")

    _play(next_door, tmp_path, choosing, rounds=4, resuming=False, turns_at_once=False)

    at_the_end = choosing.prompts["ゲン"][-1]
    assert 0 < at_the_end.find("雪の峠道にやってきた。") < at_the_end.find(f"{_HARU}{_FELL}")
    assert f'"{_HARU}" ({_FALLEN})' in at_the_end
    assert _FELL not in choosing.prompts["ミオ"][-1]


def test_person_who_falls_past_a_place_lies_at_that_place(tmp_path: Path) -> None:
    """集会所と廃村の広場を抜けて雪の峠道へ向かうハルが、集会所を過ぎた所で倒れると、体は歩き出した北の竪坑口ではなく、集会所のゲンから見える。"""
    choosing = _MioTendsHaru(tends=False)
    mine = _mine(tmp_path, *_IS_HURT)
    written = mine.read_text(encoding="utf-8")
    for old, new in (
        ("ends: [snow_pass, village_square], travel_ticks: 9", "ends: [snow_pass, village_square], travel_ticks: 2"),
        (f"{_GEN}\n    spawn_spot: snow_pass\n", f"{_GEN}\n    spawn_spot: assembly_hall\n"),
    ):
        assert written.count(old) == 1, old
        written = written.replace(old, new)
    mine.write_text(written, encoding="utf-8")

    _play(mine, tmp_path, choosing, rounds=8, resuming=False, turns_at_once=False)

    in_the_hall = choosing.prompts["ゲン"][-1]
    assert f'"{_HARU}" ({_FALLEN})' in in_the_hall
    assert f"{_HARU}{_FELL}" in in_the_hall
    assert _FELL not in choosing.prompts["ミオ"][-1]


def test_poisoned_climber_lies_where_they_set_off_on_the_island(tmp_path: Path) -> None:
    """無人島で、山麓から 2 tick の石段を山道へ登るエイダが途中で毒で倒れると、体は山麓のリオのそばに倒れて見え、倒れた文もリオに届く。着くはずの時刻を過ぎても、山道のノアのそばには現れない。"""
    people = {
        "ada": Standing("foothills", max_hp=2),
        "noah": Standing("mountain_path"),
        "rio": Standing("foothills"),
    }
    island = write_arranged_island(tmp_path, people, CLEAR_ALL_ALONG)
    written = island.read_text(encoding="utf-8")
    assert written.count("\nhappenings:\n") == 1
    bitten = """
happenings:
  bitten:
    condition: { tick_at_least: 0 }
    once: true
    effect: { add_status_effect: { who: { named: ada }, status_effect: poison, ticks: 9 } }
"""
    island.write_text(written.replace("\nhappenings:\n", bitten), encoding="utf-8")

    run = play_island(island, {"エイダ": walk(0, "山道"), "ノア": [], "リオ": []}, rounds=10)

    beside = f"({_FALLEN})"
    assert beside in run.scene("リオ", 7) and beside not in run.scene("ノア", 7)
    assert _FELL in run.prompts["リオ"][-1][1]
    for text in (_FELL, "やってきた。"):
        assert text not in run.prompts["ノア"][-1][1]
