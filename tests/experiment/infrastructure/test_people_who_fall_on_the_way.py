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
_ON_THE_WAY = "「雪の峠道」へ向かう途中の"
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
    """廃坑の山村で、雪の峠道へ 5 tick の道を歩き出したハルが、飢え・状態の痛手・出来事の痛手・即死のどれで倒れても、体は北の竪坑口のミオから見え、「雪の峠道」へ向かう途中で倒れたと行き先を言う文もミオに 1 回届く。着くはずの巡りを過ぎても、峠道のゲンには姿も文も届かず、ミオに「やってきた」文も届かない。"""
    choosing = _MioTendsHaru(tends=False)

    _play(_mine(tmp_path, *changes), tmp_path, choosing, rounds=8, resuming=False, turns_at_once=False)

    at_the_start, at_the_end = choosing.prompts["ミオ"][-1], choosing.prompts["ゲン"][-1]
    assert f'"ハル" ({seen_as})' in at_the_start
    assert at_the_start.count(f"{_ON_THE_WAY}ハル{text}") == 1
    assert "にやってきた。" not in at_the_start
    assert _HARU not in at_the_end and text not in at_the_end


def _watched_by_gen(root: Path, *changes: tuple[str, str]) -> Path:
    """ハルを知らないゲンも、ハルとミオのいる北の竪坑口にいる。"""
    mine = _mine(root, *changes)
    written = mine.read_text(encoding="utf-8")
    on_the_pass = f"{_GEN}\n    spawn_spot: snow_pass\n"
    assert written.count(on_the_pass) == 1
    mine.write_text(written.replace(on_the_pass, f"{_GEN}\n    spawn_spot: north_shaft_head\n"), encoding="utf-8")
    return mine


@pytest.mark.parametrize(("changes", "text"), [(_IS_HURT, _FELL), (_IS_KILLED, _DIED_AT_ONCE)])
def test_one_who_does_not_know_them_is_told_of_their_looks(
    tmp_path: Path, changes: tuple[tuple[str, str], ...], text: str
) -> None:
    """ハルの名前を知らないゲンが出発点にいると、途中で倒れたときも即死したときも、「「雪の峠道」へ向かう途中の測量具を背負った年かさの男が…」と、名前の代わりに見た目を言う文が届く。"""
    choosing = _MioTendsHaru(tends=False)

    _play(_watched_by_gen(tmp_path, *changes), tmp_path, choosing, rounds=4, resuming=False, turns_at_once=False)

    assert f"{_ON_THE_WAY}{_HARU}{text}" in choosing.prompts["ゲン"][-1]
    assert f"ハル{text}" not in choosing.prompts["ゲン"][-1]


_SHAFT_WIND = "outdoor: true, temperature: cold, ambient_sound: 竪坑の底から吹き上がる冷たい風の音 }"
_DARK_SHAFT_HEAD = (f"{{ lighting: bright, {_SHAFT_WIND}", f"{{ lighting: dusky, {_SHAFT_WIND}")


@pytest.mark.parametrize(
    ("changes", "in_the_dark"),
    [(_IS_HURT, "暗がりで、誰かが倒れた。"), (_IS_KILLED, "暗がりで、誰かが倒れ、息をしなくなった。")],
)
def test_the_dark_hides_who_fell_and_where_they_were_heading(
    tmp_path: Path, changes: tuple[tuple[str, str], ...], in_the_dark: str
) -> None:
    """出発点が薄暗いと、そこにいるミオにもゲンにも、誰が倒れたのかも、どこへ向かっていたのかも言わない文が届く。"""
    choosing = _MioTendsHaru(tends=False)
    mine = _watched_by_gen(tmp_path, *changes, _DARK_SHAFT_HEAD)

    _play(mine, tmp_path, choosing, rounds=4, resuming=False, turns_at_once=False)

    for watching in ("ミオ", "ゲン"):
        assert choosing.prompts[watching][-1].count(in_the_dark) == 1
        for told in ("向かう途中", _FELL, _DIED_AT_ONCE):
            assert told not in choosing.prompts[watching][-1]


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
    """峠道まで 1 tick の道で、着いた tick に飢えて倒れると、体は峠道にあり、ゲンには、やってきた文と倒れた文がこの順に届く。もう着いているので、向かう途中とは言わない。"""
    choosing = _MioTendsHaru(tends=False)
    next_door = _mine(tmp_path, *_STARVES)
    next_door.write_text(next_door.read_text("utf-8").replace("travel_ticks: 5", "travel_ticks: 1"), encoding="utf-8")

    _play(next_door, tmp_path, choosing, rounds=4, resuming=False, turns_at_once=False)

    at_the_end = choosing.prompts["ゲン"][-1]
    assert 0 < at_the_end.find("雪の峠道にやってきた。") < at_the_end.find(f"{_HARU}{_FELL}")
    assert f'"{_HARU}" ({_FALLEN})' in at_the_end
    assert _ON_THE_WAY not in at_the_end
    assert _FELL not in choosing.prompts["ミオ"][-1]


def test_one_who_arrives_as_someone_falls_sees_the_fall(tmp_path: Path) -> None:
    """雪の峠道から 1 tick で北の竪坑口に着いたゲンは、着いた tick に、そこに立っていたハルが飢えて倒れるのを見る。"""
    choosing = _ByPerson({"ゲン": [("travel_to", {"destination": "北の竪坑口"})]})
    mine = _mine(tmp_path, *_STARVES)
    mine.write_text(mine.read_text("utf-8").replace("travel_ticks: 5", "travel_ticks: 1"), encoding="utf-8")

    _play(mine, tmp_path, choosing, rounds=3, resuming=False, turns_at_once=False)

    assert f"{_HARU}{_FELL}" in choosing.prompts["ゲン"][-1]


def test_person_who_falls_past_a_place_lies_at_that_place(tmp_path: Path) -> None:
    """集会所と廃村の広場を抜けて雪の峠道へ向かうハルが、集会所を過ぎた所で倒れると、体は歩き出した北の竪坑口ではなく、集会所のゲンから見える。文は、次に着くはずだった廃村の広場ではなく、向かっていた「雪の峠道」を言う。"""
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
    assert f"{_ON_THE_WAY}{_HARU}{_FELL}" in in_the_hall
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
    assert len(run.told("リオ", _FELL)) == 1 and run.told("リオ", "「山道」へ向かう途中の") == run.told("リオ", _FELL)
    for text in (_FELL, "やってきた。"):
        assert text not in run.prompts["ノア"][-1][1]
