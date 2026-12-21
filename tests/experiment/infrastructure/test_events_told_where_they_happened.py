"""run の配線 (GameWorldPlay) で、倒れた・死んだ・襲われたことが、起きた場所で、そのときそこにいた人に届くことを保証する。同じ確定の出来事が体や見ていた人を別の場所へ移しても変わらない (#2583)。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson
from tests.support.survival_island_play import CLEAR_ALL_ALONG, IslandRun, Standing, play_island, write_arranged_island

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU = "測量具を背負った年かさの男"
_FELL, _DIED, _AT_ONCE = "が倒れ、動かなくなった。", "が、息を引き取った。", "が倒れ、そのまま息絶えた。"
_AWAY = "{ teleport: { who: { named: haru }, to: village_square } }, { teleport: { who: { named: mio }, to: assembly_hall } }"


def _mine(root: Path, *changes: tuple[str, str]) -> Path:
    """ハルとミオが北の竪坑口に、ゲンが廃村の広場に、サヨが集会所にいる廃坑の山村。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    for old, new in (
        (
            "煤けた坑夫の上着を着た初老の男\n    spawn_spot: south_adit_mouth\n",
            "煤けた坑夫の上着を着た初老の男\n    spawn_spot: village_square\n",
        ),
        *changes,
    ):
        assert mine.count(old) == 1, old
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _happens(condition: str, *steps: str) -> tuple[str, str]:
    return (
        "\nhappenings:\n",
        f"\nhappenings:\n  carried_out:\n    condition: {condition}\n    once: true\n"
        f"    effect: {{ sequence: {{ steps: [{', '.join(steps)}] }} }}\n",
    )


_FRAIL = (f"    appearance: {_HARU}\n", f"    appearance: {_HARU}\n    max_hp: 1\n")
_STARVING = (_FRAIL, ("hunger: { starvation_damage: 1 }", "hunger: { starvation_damage: 1, per_tick: 100 }"))
_NO_GRACE = ("\nrules:\n", "\nrules:\n  death: { grace: 1 }\n")
_HURT, _KILLED = "{ damage: { who: { named: haru }, amount: 100 } }", "{ kill: { who: { named: haru } } }"


@pytest.mark.parametrize(
    ("changes", "text"),
    [
        pytest.param((*_STARVING, _happens("{ is_down: { named: haru } }", _AWAY)), _FELL, id="fell_as_time_passed"),
        pytest.param(
            (*_STARVING, _NO_GRACE, _happens("{ not: { is_alive: { named: haru } } }", _AWAY)),
            _DIED,
            id="died_as_time_passed",
        ),
        pytest.param((_happens("{ tick_at_least: 1 }", _HURT, _AWAY),), _FELL, id="hurt_then_moved"),
        pytest.param((_happens("{ tick_at_least: 1 }", _KILLED, _AWAY),), _AT_ONCE, id="killed_then_moved"),
    ],
)
def test_the_one_beside_is_told_even_when_both_are_moved_in_the_same_commit(
    tmp_path: Path, changes: tuple[tuple[str, str], ...], text: str
) -> None:
    """北の竪坑口でハルが倒れるか死ぬのと同じ確定で、ハルの体が廃村の広場へ、見ていたミオが集会所へ移されても、その文はミオに 1 回届く。体が運ばれた先のゲンと、ミオが移された先のサヨには届かない。"""
    choosing = _ByPerson({})

    _play(_mine(tmp_path, *changes), tmp_path, choosing, rounds=5, resuming=False, turns_at_once=False)

    assert choosing.prompts["ミオ"][-1].count(f"ハル{text}") == 1
    assert "現在地: 集会所" in choosing.prompts["ミオ"][-1]
    for elsewhere in ("ゲン", "サヨ"):
        assert text not in choosing.prompts[elsewhere][-1]


def test_the_one_moved_before_the_blow_falls_where_they_were_taken(tmp_path: Path) -> None:
    """出来事が先にハルを廃村の広場へ移してから痛手を与えると、倒れたのは広場なので、広場のゲンに届き、北の竪坑口のミオには届かない。"""
    choosing = _ByPerson({})
    moved_first = _happens("{ tick_at_least: 1 }", "{ teleport: { who: { named: haru }, to: village_square } }", _HURT)

    _play(_mine(tmp_path, moved_first), tmp_path, choosing, rounds=4, resuming=False, turns_at_once=False)

    assert f"{_HARU}{_FELL}" in choosing.prompts["ゲン"][-1]
    assert _FELL not in choosing.prompts["ミオ"][-1]


def _crab_fells_rio(root: Path, **moved_to: str) -> IslandRun:
    """干潟のカニに、ノアのそばでリオが襲われて倒れ、同じ確定で moved_to の人が移される。エイダは離れた拠点で音だけを聞く。"""
    people = {
        "noah": Standing("tidal_pools"),
        "rio": Standing("tidal_pools", max_hp=1),
        "ada": Standing("campsite"),
    }
    island = write_arranged_island(root, people, CLEAR_ALL_ALONG)
    written = island.read_text(encoding="utf-8")
    assert written.count("\nhappenings:\n") == 1
    moves = (f"{{ teleport: {{ who: {{ named: {person} }}, to: {spot} }} }}" for person, spot in moved_to.items())
    island.write_text(written.replace(*_happens("{ is_down: { named: rio } }", *moves)), encoding="utf-8")
    return play_island(island, {"ノア": [], "リオ": [], "エイダ": []}, rounds=3)


def test_a_beast_attack_is_told_where_it_struck_on_the_island(tmp_path: Path) -> None:
    """無人島で、干潟のカニに襲われて倒れたリオと、そばのノアが、同じ確定で拠点へ運ばれても、襲った文と倒れた文はノアに届き、拠点のエイダには届かない。"""
    run = _crab_fells_rio(tmp_path, noah="campsite", rio="campsite")

    assert "現在地: 拠点" in run.prompts["ノア"][-1][1]
    assert run.told("ノア", _FELL)
    assert run.told("ノア", "に襲いかかった。")
    for text in ("襲いかかった。", _FELL):
        assert run.told("エイダ", text) == []


def test_one_who_only_heard_the_attack_hears_it_from_where_they_were(tmp_path: Path) -> None:
    """離れた拠点で音だけを聞いたエイダが、同じ確定で干潟へ移されても、拠点からの聞こえ方の「どこかで何かがぶつかる音がした。」が届き、倒れた文は届かない。"""
    run = _crab_fells_rio(tmp_path, ada="tidal_pools")

    assert "現在地: 干潟" in run.prompts["エイダ"][-1][1]
    assert len(run.told("エイダ", "どこかで何かがぶつかる音がした。")) == 1
    assert run.told("エイダ", _FELL) == []
