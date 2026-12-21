"""獣の攻撃が当たると、種類に書いた見込みで、書いた状態が付くことを、時間を進める手順 (AcceptWorldTimePassage) を通して保証する (D2651)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.person import StatusEffect, WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId, SpotId, StatusEffectType, WorldTick
from tests.game_world.application.monster.test_monsters_come_and_go import _HARU, _MIO, _SWAMP, _Swamp
from tests.game_world.support.swamp_at_night import SWAMP_AT_NIGHT
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_VENOM = StatusEffectType("venom")
_BITTEN = "大蛇に襲われた。"
_BEGAN = "体の奥から熱がこみ上げてきた。"
_ATTACK = "attack: { damage: 5, every: 1 }"


def _bites(every: int = 1, ticks: int = 4, chance: float = 1) -> str:
    """tick 1 から沼にいて、噛むと毎 tick 2 の毒が ``ticks`` のあいだ回る大蛇。"""
    added = f"add_status_effect: {{ status_effect: venom, ticks: {ticks}, chance: {chance} }}"
    scenario = SWAMP_AT_NIGHT.replace("    present_while: { time_of_day_is: night }\n", "").replace(
        _ATTACK, f"attack: {{ damage: 5, every: {every}, {added} }}"
    )
    return (
        scenario
        + """status_effects:
  venom:
    name: 毒
    damage_per_tick: 2
    feels: 体が熱い。
    began_text: 体の奥から熱がこみ上げてきた。
    ended_text: 熱が引いた。
"""
    )


def _venom_of(swamp: _Swamp, person: PersonId = _HARU) -> list[int]:
    """その人の体に残る毒の期限。倒れた人のものも読む。"""
    effects = swamp.read(lambda session: session.facts().vitals(person).memento().status_effects)
    return [effect.expires_at.value for effect in effects if effect.kind == _VENOM]


def _hurt(person: PersonId, amount: int):
    def hurt(session: WorldSession) -> None:
        session.aggregates().vitals(person).take_damage(
            Damage(amount), session.facts().now(), WorldHappening(), happened=UNWATCHED
        )

    return hurt


def _draws_left_the_same(swamp: _Swamp, ticks: int) -> bool:
    before = swamp.random.state()
    swamp.pass_time(ticks)
    return swamp.random.state() == before


@pytest.mark.parametrize(("chance", "expires_at"), [(1, [5]), (0, [])], ids=["always", "never"])
def test_bite_adds_the_venom_by_its_chance(tmp_path: Path, chance: float, expires_at: list[int]) -> None:
    """tick 1 に噛まれたハルには、見込み 1 なら 4 tick 後の tick 5 まで続く毒が付き、見込み 0 なら付かない。どちらも噛まれた痛手 5 は受け、岸辺のミオには何も起きない。"""
    swamp = _Swamp(tmp_path, _bites(chance=chance))

    swamp.pass_time()

    assert _venom_of(swamp) == expires_at
    assert swamp.hp_of(_HARU) == 95
    assert (_venom_of(swamp, _MIO), swamp.hp_of(_MIO)) == ([], 100)


def test_venom_first_hurts_on_the_tick_after_the_bite(tmp_path: Path) -> None:
    """10 tick に 1 回だけ噛む大蛇の 4 tick の毒は、噛まれた tick 1 には噛まれた痛手 5 だけ、tick 2 から 5 に 2 ずつ痛み、tick 6 には痛まない。"""
    swamp = _Swamp(tmp_path, _bites(every=10))

    hp = []
    for _ in range(6):
        swamp.pass_time()
        hp.append(swamp.hp_of(_HARU))

    assert hp == [95, 93, 91, 89, 87, 87]


def test_bitten_person_is_told_of_the_bite_and_then_of_the_venom(tmp_path: Path) -> None:
    """噛まれたハルには「大蛇に襲われた。」のすぐあとに毒の始まりの文が届く。噛まれ続けても、始まりの文は初めの 1 回だけ。"""
    swamp = _Swamp(tmp_path, _bites())

    swamp.pass_time(3)

    told = swamp.observations.by_person[_HARU]
    assert told[told.index(_BITTEN) + 1] == _BEGAN
    assert (told.count(_BITTEN), told.count(_BEGAN)) == (3, 1)


def test_onlooker_is_told_of_the_bite_only(tmp_path: Path) -> None:
    """沼に並んで立つハルとミオの片方が噛まれて毒が回ると、もう片方には襲いかかったことだけが届き、毒の始まりの文は届かない。"""
    swamp = _Swamp(tmp_path, _bites(every=10))
    swamp.move(_MIO, _SWAMP)
    swamp.observations.by_person.clear()

    swamp.pass_time()

    bitten, onlooker = (_HARU, _MIO) if _venom_of(swamp, _HARU) else (_MIO, _HARU)
    assert swamp.observations.by_person[bitten][-2:] == [_BITTEN, _BEGAN]
    assert not {_BITTEN, _BEGAN} & set(swamp.observations.by_person[onlooker])
    assert any("襲いかかった。" in text for text in swamp.observations.by_person[onlooker])


def test_person_felled_by_the_bite_gets_the_venom_but_is_not_told_of_it(tmp_path: Path) -> None:
    """HP 5 のハルが噛まれて倒れても毒は付くが、気を失っているので始まりの文は届かない。倒れた人は襲われないので、毒は延びず、倒れているあいだは痛まない。"""
    swamp = _Swamp(tmp_path, _bites())
    swamp.read(_hurt(_HARU, 95))

    swamp.pass_time(2)

    assert swamp.hp_of(_HARU) == 0
    assert _venom_of(swamp) == [5]
    assert _BEGAN not in swamp.observations.by_person.get(_HARU, [])


@pytest.mark.parametrize(("already", "expires_at"), [(20, [20]), (3, [5])], ids=["longer", "shorter"])
def test_bite_keeps_the_later_end_of_the_same_venom(tmp_path: Path, already: int, expires_at: list[int]) -> None:
    """すでに毒の回っているハルが tick 1 に 4 tick の毒を受けると、前の期限 tick 20 のほうが遅ければそのまま、tick 3 なら tick 5 まで延びる。"""
    swamp = _Swamp(tmp_path, _bites())
    venom = swamp.design.nouns.status_effect_of(_VENOM)
    swamp.read(lambda s: s.aggregates().vitals(_HARU).add_status_effect(StatusEffect(venom, WorldTick(already))))

    swamp.pass_time()

    assert _venom_of(swamp) == expires_at


def test_tick_without_a_bite_adds_nothing_and_draws_nothing(tmp_path: Path) -> None:
    """3 tick に 1 回だけ噛む大蛇は、tick 1 に噛んだあと、睨むだけの tick 2 と 3 には毒を延ばさず、乱数も引かない。"""
    swamp = _Swamp(tmp_path, _bites(every=3))
    swamp.pass_time()

    assert _draws_left_the_same(swamp, ticks=2)
    assert _venom_of(swamp) == [5]


def test_attack_without_a_status_effect_draws_nothing(tmp_path: Path) -> None:
    """状態を書かない大蛇は、ハルを追い始めたあとは、噛んでも乱数を引かない。だから、書かない獣のいる世界の乱数の並びは変わらない。"""
    swamp = _Swamp(tmp_path, SWAMP_AT_NIGHT.replace("    present_while: { time_of_day_is: night }\n", ""))
    swamp.pass_time()

    assert _draws_left_the_same(swamp, ticks=2)
    assert swamp.hp_of(_HARU) == 85
