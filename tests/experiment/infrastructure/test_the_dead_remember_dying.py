"""run の配線 (GameWorldPlay) で、死んだ人の記憶を書き起こす材料に、自分が死んだことが 1 回だけ入り、ほかの人の材料には入らないことを保証する (#2699)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.survival_island_play import CLEAR_ALL_ALONG, IslandRun, Standing, play_island, write_arranged_island

_AT_ONCE, _AFTER_FALLING = "あなたはその場で息絶えた。", "あなたは倒れて動けないまま、息を引き取った。"
_KILLED = "\nhappenings:\n  strikes_rio:\n    condition: { tick_at_least: 1 }\n    once: true\n    effect: { kill: { who: { named: rio } } }\n"


def _rio_dies(root: Path, *, killed: bool, departed_persons_act: bool) -> IslandRun:
    """干潟で、ノアのそばのリオが、出来事でその場で死ぬか、カニに襲われて倒れ、2 巡りの猶予を使い切って死ぬ。エイダは離れた拠点で音だけを聞く。"""
    people = {
        "noah": Standing("tidal_pools"),
        "rio": Standing("tidal_pools", max_hp=100 if killed else 1),
        "ada": Standing("campsite"),
    }
    island = write_arranged_island(root, people, CLEAR_ALL_ALONG)
    written = island.read_text(encoding="utf-8")
    acts = str(departed_persons_act).lower()
    for old, new in (
        ("\nrules:\n", f"\nrules:\n  death: {{ grace: 2 }}\n  departed_persons_act: {acts}\n"),
        ("\nhappenings:\n", _KILLED if killed else "\nhappenings:\n"),
    ):
        assert written.count(old) == 1, old
        written = written.replace(old, new)
    island.write_text(written, encoding="utf-8")
    return play_island(island, {"ノア": [], "リオ": [], "エイダ": []}, rounds=6)


@pytest.mark.parametrize("departed_persons_act", [True, False], ids=["departed_act", "departed_do_not_act"])
@pytest.mark.parametrize(
    ("killed", "told", "untold"),
    [(True, _AT_ONCE, _AFTER_FALLING), (False, _AFTER_FALLING, _AT_ONCE)],
    ids=["on_the_spot", "after_falling"],
)
def test_the_dead_remember_dying_once_and_no_one_else_does(
    tmp_path: Path, killed: bool, told: str, untold: str, departed_persons_act: bool
) -> None:
    """去った人が動く世界でも動かない世界でも、その場で死んだリオの記憶の材料には「あなたはその場で息絶えた。」が、倒れてから死んだリオの材料には「あなたは倒れて動けないまま、息を引き取った。」が、1 行だけ入る。「…が倒れ、そのまま息絶えた。」のような外から見た死の文は入らず、そばで見ていたノアにも、離れて音だけを聞くエイダにも、リオ本人への文は入らない。"""
    run = _rio_dies(tmp_path, killed=killed, departed_persons_act=departed_persons_act)

    rio = run.lived["リオ"].splitlines()
    assert sum(told in line for line in rio) == 1
    assert untold not in run.lived["リオ"]
    assert sum("息" in line for line in rio) == 1
    for other in ("ノア", "エイダ"):
        assert run.lived[other] and told not in run.lived[other] and untold not in run.lived[other]
    assert "息" in run.lived["ノア"]
