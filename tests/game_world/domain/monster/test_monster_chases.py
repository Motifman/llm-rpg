"""Monster が人を見て追い、襲い、見失えば探し、逃げることを、ねぐら (den) と隣の 2 か所 (east、west) の道で、気性ごとに保証する。"""

from __future__ import annotations

from dataclasses import replace
from typing import final

from ai_rpg_world.game_world.domain.declaration.monster import (
    Hostile,
    MonsterAttack,
    MonsterSenses,
    MonsterSpecDeclaration,
    Retaliating,
    Temperament,
    Territorial,
    Timid,
)
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.monster import (
    AttackPerson,
    Chasing,
    Fleeing,
    Investigating,
    Monster,
    MonsterState,
    MoveAlong,
    Resting,
    Returning,
    Searching,
    StayPut,
)
from ai_rpg_world.game_world.domain.sound import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    HitPoints,
    MonsterId,
    MonsterNumber,
    PersonId,
    Rate,
    SpotId,
    Ticks,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import NoRoute, PersonLeaving, Route
from tests.game_world.domain.whereabouts._builders import path
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.monster_senses_for_tests import MonsterSensesForTests

_DEN, _EAST, _WEST = SpotId("den"), SpotId("east"), SpotId("west")
_HARU, _MIO = PersonId("haru"), PersonId("mio")
_PATHS = {
    frozenset({_DEN, _EAST}): path("den_east", "den", "east", ticks=1),
    frozenset({_DEN, _WEST}): path("den_west", "den", "west", ticks=1),
}


@final
class _Ways:
    def route(self, start: SpotId, destination: SpotId, within: frozenset[SpotId]) -> Route | NoRoute:
        passage = _PATHS.get(frozenset({start, destination}))
        if passage is None or not {start, destination} <= within:
            return NoRoute()
        return Route(start=start, passages=(passage,))

    def neighbours(self, spot: SpotId, within: frozenset[SpotId]) -> tuple[SpotId, ...]:
        return tuple(end for end in ((_EAST, _WEST) if spot == _DEN else (_DEN,)) if end in within)


def _move_to(start: SpotId, destination: SpotId) -> MoveAlong:
    route = _Ways().route(start, destination, frozenset({_DEN, _EAST, _WEST}))
    assert isinstance(route, Route)
    return MoveAlong(route)


def _spec(temperament: Temperament = Hostile(), **changes: object) -> MonsterSpecDeclaration:
    return replace(monster_spec(), temperament=temperament, **changes)


def _beast(
    state: MonsterState = Resting(),
    spec: MonsterSpecDeclaration | None = None,
    hp: int = 60,
    territory: tuple[str, ...] = ("den", "east", "west"),
) -> Monster:
    return Monster(
        MonsterId("beast_1"),
        spec or _spec(),
        monster_spawn("beast", "den", territory=territory),
        MonsterNumber(1),
        HitPoints(hp, 60),
        state,
    )


def _senses(
    standing: dict[SpotId, tuple[PersonId, ...]] | None = None,
    leaving: tuple[PersonLeaving, ...] = (),
    fractions: tuple[float, ...] = (),
) -> MonsterSensesForTests:
    return MonsterSensesForTests(_Ways(), standing=standing, leaving=leaving, fractions=fractions)


def _sensed(beast: Monster, here: SpotId, senses: MonsterSensesForTests, now: int) -> Monster:
    beast.sense(here, senses, WorldTick(now))
    return beast


class TestHostileBeastChasesAndAttacks:
    """見た人を追う獣 (Hostile) が、同じ場所の立っている人を `every` ごとに襲うことを保証する。"""

    def test_resting_beast_seeing_a_person_chases_and_attacks_at_once(self) -> None:
        """眠る獣がねぐらに立つ haru を見ると、追う状態になり、同じ tick に 15 の痛手で襲う。"""
        senses = _senses({_DEN: (_HARU,)})
        beast = _sensed(_beast(), _DEN, senses, 1)

        assert beast.state() == Chasing(prey=_HARU)
        assert beast.next_move(_DEN, senses, WorldTick(1)) == AttackPerson(_HARU, Damage(15))

    def test_beast_attacking_every_tick_attacks_again_next_tick(self) -> None:
        """tick 1 に襲った獣 (every 1) は、tick 2 にもう一度襲う。"""
        senses = _senses({_DEN: (_HARU,)})
        beast = _beast(Chasing(prey=_HARU))
        beast.remember_attack_on(_HARU, WorldTick(1))

        assert beast.next_move(_DEN, senses, WorldTick(2)) == AttackPerson(_HARU, Damage(15))

    def test_beast_attacking_every_two_ticks_waits_a_tick(self) -> None:
        """every 2 の獣は、tick 1 に襲ったら tick 2 は襲わずにとどまり、tick 3 に襲う。"""
        senses = _senses({_DEN: (_HARU,)})
        beast = _beast(Chasing(prey=_HARU), _spec(attack=MonsterAttack(damage=Damage(15), every=Ticks(2))))
        beast.remember_attack_on(_HARU, WorldTick(1))

        assert beast.next_move(_DEN, senses, WorldTick(2)) == StayPut()
        assert beast.next_move(_DEN, senses, WorldTick(3)) == AttackPerson(_HARU, Damage(15))

    def test_beast_picks_one_of_two_people_by_the_draw(self) -> None:
        """ねぐらに haru と mio が立っていると、くじ 0.6 なら 2 人目の mio を、くじ 0.0 なら 1 人目の haru を追う。"""
        second = _sensed(_beast(), _DEN, _senses({_DEN: (_HARU, _MIO)}, fractions=(0.6,)), 1)
        first = _sensed(_beast(), _DEN, _senses({_DEN: (_HARU, _MIO)}, fractions=(0.0,)), 1)

        assert (second.state(), first.state()) == (Chasing(prey=_MIO), Chasing(prey=_HARU))

    def test_beast_whose_prey_fell_turns_on_another_standing_person(self) -> None:
        """haru を追っていた獣は、haru が倒れて見えず、mio が立っていれば mio を追う。"""
        beast = _sensed(_beast(Chasing(prey=_HARU)), _DEN, _senses({_DEN: (_MIO,)}), 2)

        assert beast.state() == Chasing(prey=_MIO)

    def test_turning_on_another_person_does_not_reset_the_attack_interval(self) -> None:
        """every 2 の獣が tick 1 に haru を襲い、tick 2 に mio へ追う相手を替えても、tick 2 には襲わない。"""
        senses = _senses({_DEN: (_MIO,)})
        beast = _beast(Chasing(prey=_HARU), _spec(attack=MonsterAttack(damage=Damage(15), every=Ticks(2))))
        beast.remember_attack_on(_HARU, WorldTick(1))

        _sensed(beast, _DEN, senses, 2)

        assert (beast.state(), beast.next_move(_DEN, senses, WorldTick(2))) == (Chasing(prey=_MIO), StayPut())

    def test_prey_seen_leaving_is_followed_through_its_passage(self) -> None:
        """追っていた haru が east へ出ていくのを見ると、east をたどる追う状態になり、east へ歩き出す。"""
        senses = _senses(leaving=(PersonLeaving(_HARU, _DEN, _EAST),))
        beast = _sensed(_beast(Chasing(prey=_HARU), _spec(temperament=Hostile())), _DEN, senses, 2)

        assert beast.state() == Chasing(prey=_HARU, following=_EAST)
        assert beast.next_move(_DEN, senses, WorldTick(2)) == _move_to(_DEN, _EAST)

    def test_prey_no_longer_standing_is_searched_for_where_it_was_lost(self) -> None:
        """追っていた haru が見えなくなる (倒れた、出ていくのを見ていない) と、その場所 east を tick 3 から探す。"""
        beast = _sensed(_beast(Chasing(prey=_HARU)), _EAST, _senses(), 3)

        assert beast.state() == Searching(spot=_EAST, since=WorldTick(3))

    def test_searching_beast_gives_up_after_four_ticks(self) -> None:
        """tick 3 から探す獣は、tick 7 に帰りはじめる。"""
        beast = _sensed(_beast(Searching(spot=_EAST, since=WorldTick(3))), _EAST, _senses(), 7)

        assert beast.state() == Returning()

    def test_struck_beast_chases_who_struck_it(self) -> None:
        """眠る獣が haru に打たれると、haru を追う状態になる。"""
        beast = _beast()

        beast.take_damage(Damage(10), _HARU, WorldTick(1))

        assert beast.state() == Chasing(prey=_HARU)


class TestHostileBeastStaysInItsTerritory:
    """縄張りがねぐらだけの獣 (Hostile) が、縄張りの外へ追わず、際で探して帰り、逃げる先も縄張りの中に限ることを保証する。"""

    def test_prey_leaving_the_territory_is_not_followed_out(self) -> None:
        """縄張りがねぐらだけの獣は、追っていた haru が east へ出ていくのを見ても、east へ歩き出さずにねぐらにとどまる。"""
        senses = _senses(leaving=(PersonLeaving(_HARU, _DEN, _EAST),))
        beast = _sensed(_beast(Chasing(prey=_HARU), territory=("den",)), _DEN, senses, 2)

        assert beast.next_move(_DEN, senses, WorldTick(2)) == StayPut()

    def test_prey_lost_beyond_the_territory_is_searched_for_at_the_edge_then_given_up(self) -> None:
        """縄張りの外へ出た haru を見失った獣は、tick 3 から縄張りの際 (ねぐら) で探し、tick 7 にあきらめてねぐらで休む。"""
        beast = _beast(Chasing(prey=_HARU, following=_EAST), territory=("den",))

        searching = _sensed(beast, _DEN, _senses(), 3).state()
        given_up = _sensed(beast, _DEN, _senses(), 7).state()

        assert (searching, given_up) == (Searching(spot=_DEN, since=WorldTick(3)), Resting())

    def test_fleeing_beast_with_no_neighbour_in_its_territory_stays_put(self) -> None:
        """縄張りがねぐらだけの臆病な獣は、ねぐらで haru を見て逃げても、隣の east・west へは歩き出さずにとどまる。"""
        senses = _senses({_DEN: (_HARU,)}, fractions=(0.0,))
        beast = _sensed(_beast(spec=_spec(Timid()), territory=("den",)), _DEN, senses, 1)

        assert beast.next_move(_DEN, senses, WorldTick(1)) == StayPut()

    def test_fleeing_beast_picks_only_a_neighbour_inside_its_territory(self) -> None:
        """縄張りがねぐらと west の臆病な獣は、ねぐらで haru から逃げるとき、くじを引かずに west へ歩き出す。"""
        senses = _senses({_DEN: (_HARU,)})
        beast = _sensed(_beast(spec=_spec(Timid()), territory=("den", "west")), _DEN, senses, 1)

        assert beast.next_move(_DEN, senses, WorldTick(1)) == _move_to(_DEN, _WEST)


class TestOtherTemperaments:
    """縄張りの獣・打たれて追う獣・臆病な獣が、monster.md の表どおりに人に応じることを保証する。"""

    def test_territorial_beast_ignores_people_outside_its_territory(self) -> None:
        """縄張りがねぐらだけの獣は、east に立つ haru を見ても追わない。"""
        beast = _sensed(
            _beast(Investigating(spot=_EAST, since=WorldTick(1)), _spec(Territorial()), territory=("den",)),
            _EAST,
            _senses({_EAST: (_HARU,)}),
            2,
        )

        assert beast.state() == Investigating(spot=_EAST, since=WorldTick(1))

    def test_territorial_beast_keeps_chasing_inside_its_territory(self) -> None:
        """縄張りの獣は、ねぐら (縄張りの中) に立つ haru を見れば追い続ける。"""
        beast = _sensed(
            _beast(Chasing(prey=_HARU), _spec(Territorial()), territory=("den",)), _DEN, _senses({_DEN: (_HARU,)}), 2
        )

        assert beast.state() == Chasing(prey=_HARU)

    def test_territorial_beast_lets_prey_go_out_of_its_territory_and_does_not_search(self) -> None:
        """縄張りの獣は、追っていた haru が縄張りの外の east へ出ていくと、追わずに帰る。見失っても探さない。"""
        leaving = _sensed(
            _beast(Chasing(prey=_HARU), _spec(Territorial()), territory=("den",)),
            _DEN,
            _senses(leaving=(PersonLeaving(_HARU, _DEN, _EAST),)),
            2,
        )
        lost = _sensed(_beast(Chasing(prey=_HARU), _spec(Territorial()), territory=("den",)), _DEN, _senses(), 2)

        assert (leaving.state(), lost.state()) == (Resting(), Resting())

    def test_retaliating_beast_does_not_chase_on_sight_but_chases_who_struck_it(self) -> None:
        """打たれて追う獣は、haru を見ただけでは眠ったままで、haru に打たれると追う。"""
        beast = _sensed(_beast(spec=_spec(Retaliating())), _DEN, _senses({_DEN: (_HARU,)}), 1)
        seen_only = beast.state()

        beast.take_damage(Damage(10), _HARU, WorldTick(1))

        assert (seen_only, beast.state()) == (Resting(), Chasing(prey=_HARU))

    def test_timid_beast_flees_from_who_it_sees_and_leaves_its_den(self) -> None:
        """臆病な獣は、ねぐらで haru を見ると haru から逃げ、ねぐらの隣 (くじ 0.0 で east) へ歩き出す。"""
        senses = _senses({_DEN: (_HARU,)}, fractions=(0.0,))
        beast = _sensed(_beast(spec=_spec(Timid())), _DEN, senses, 1)

        assert beast.state() == Fleeing(threat=_HARU, last_seen=WorldTick(1))
        assert beast.next_move(_DEN, senses, WorldTick(1)) == _move_to(_DEN, _EAST)


class TestFleeing:
    """HP が flees_below を下回った獣が逃げ、脅かした人が見えなくなれば帰ることを保証する。"""

    def test_struck_below_the_rate_flees_from_who_struck_it(self) -> None:
        """flees_below 0.5 の HP 60 の獣が haru に 31 打たれて 29 になると、haru から逃げる。"""
        beast = _beast(spec=_spec(flees_below=Rate(0.5)))

        beast.take_damage(Damage(31), _HARU, WorldTick(1))

        assert beast.state() == Fleeing(threat=_HARU, last_seen=WorldTick(1))

    def test_wounded_beast_flees_from_who_it_sees(self) -> None:
        """HP 20/60 で flees_below 0.5 の獣は、haru を見ると追わずに逃げる。"""
        beast = _sensed(_beast(spec=_spec(flees_below=Rate(0.5)), hp=20), _DEN, _senses({_DEN: (_HARU,)}), 1)

        assert beast.state() == Fleeing(threat=_HARU, last_seen=WorldTick(1))

    def test_fleeing_beast_keeps_fleeing_while_the_threat_is_in_sight(self) -> None:
        """tick 1 に haru から逃げた獣は、tick 2 も haru が同じ場所に立っていれば、最後に見たのを tick 2 として逃げ続け、離れる。"""
        senses = _senses({_EAST: (_HARU,)})
        beast = _sensed(_beast(Fleeing(threat=_HARU, last_seen=WorldTick(1))), _EAST, senses, 2)

        assert beast.state() == Fleeing(threat=_HARU, last_seen=WorldTick(2))
        assert beast.next_move(_EAST, senses, WorldTick(2)) == _move_to(_EAST, _DEN)

    def test_fleeing_beast_stays_put_while_the_threat_has_been_out_of_sight_for_less_than_four_ticks(self) -> None:
        """tick 1 に最後に haru を見て east へ逃げた獣は、tick 4 まで haru が見えなくても、逃げたまま east にとどまる。"""
        senses = _senses()
        beast = _sensed(_beast(Fleeing(threat=_HARU, last_seen=WorldTick(1))), _EAST, senses, 4)

        assert beast.state() == Fleeing(threat=_HARU, last_seen=WorldTick(1))
        assert beast.next_move(_EAST, senses, WorldTick(4)) == StayPut()

    def test_fleeing_beast_goes_home_four_ticks_after_it_last_saw_the_threat(self) -> None:
        """tick 1 に最後に haru を見た獣は、tick 5 (gives_up_after 4 のあと) に帰りはじめ、ねぐらへ歩き出す。"""
        senses = _senses()
        beast = _sensed(_beast(Fleeing(threat=_HARU, last_seen=WorldTick(1))), _EAST, senses, 5)

        assert beast.state() == Returning()
        assert beast.next_move(_EAST, senses, WorldTick(5)) == _move_to(_EAST, _DEN)


class TestNightVision:
    """MonsterSenses.sees_people_in が、夜目のある獣だけ明るさを 1 段上げて人を見ることを保証する。"""

    def test_beast_with_night_vision_sees_people_in_pitch_dark(self) -> None:
        """真っ暗では、夜目のある獣は人を (形として) 見て、夜目の無い獣は見ない。"""
        with_night_vision = MonsterSenses(sees_in_dark=True, hears_from=Loudness.LOUD)
        without = MonsterSenses(sees_in_dark=False, hears_from=Loudness.LOUD)

        assert (with_night_vision.sees_people_in(Lighting.PITCH_DARK), without.sees_people_in(Lighting.PITCH_DARK)) == (
            True,
            False,
        )

    def test_beast_without_night_vision_sees_shapes_in_the_dark(self) -> None:
        """暗い (形だけ見える) 場所では、夜目の無い獣も人を見る。"""
        assert MonsterSenses(sees_in_dark=False, hears_from=Loudness.LOUD).sees_people_in(Lighting.DARK)
