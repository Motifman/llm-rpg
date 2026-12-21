"""Monster.sense が、音の帳簿のどの音で調べに行くかを決めることを、ねぐら (den) と隣の 2 か所 (east、west) だけの道で保証する。"""

from __future__ import annotations

from dataclasses import replace
from typing import final

from ai_rpg_world.game_world.domain.declaration.monster import MonsterSenses
from ai_rpg_world.game_world.domain.monster import Investigating, Monster, MonsterState, Resting, Returning, StayPut
from ai_rpg_world.game_world.domain.sound import Loudness, MadeByNoMonster, SoundLevel, SoundReach, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import HitPoints, MonsterId, MonsterNumber, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import NoRoute, NotAtSpot, Route
from tests.game_world.domain.whereabouts._builders import path
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.monster_senses_for_tests import MonsterSensesForTests
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_DEN, _EAST, _WEST = SpotId("den"), SpotId("east"), SpotId("west")
_WAYS = {_EAST: path("den_east", "den", "east", ticks=1), _WEST: path("den_west", "den", "west", ticks=1)}


@final
class _WaysFromTheDen:
    def route(self, start: SpotId, destination: SpotId, within: frozenset[SpotId]) -> Route | NoRoute:
        if not {start, destination} <= within:
            return NoRoute()
        # 本物の WorldDesign.route は出発した場所へ NoRoute を返す。自分の場所の音を道に頼らず退けることを確かめるため、わざと戻る道を返す
        if destination == _DEN:
            return Route(start=start, passages=(_WAYS[_EAST], _WAYS[_EAST]))
        if destination not in _WAYS:
            return NoRoute()
        return Route(start=start, passages=(_WAYS[destination],))

    def neighbours(self, spot: SpotId, within: frozenset[SpotId]) -> tuple[SpotId, ...]:
        return tuple(end for end in ((_EAST, _WEST) if spot == _DEN else (_DEN,)) if end in within)


def _sleeping_beast() -> Monster:
    return Monster.spawn(
        MonsterId("beast_1"),
        monster_spawn("beast", "den", territory=("den", "east", "west")),
        monster_spec(),
        MonsterNumber(1),
        WorldTick(0),
    )


def _beast(state: MonsterState, hp: int = 60) -> Monster:
    return Monster(
        MonsterId("beast_1"),
        monster_spec(),
        monster_spawn("beast", "den", territory=("den", "east", "west")),
        MonsterNumber(1),
        HitPoints(hp, 60),
        state,
    )


def _sense(beast: Monster, here: SpotId | NotAtSpot, sounds: SoundsThisTick, now: int) -> Monster:
    beast.sense(here, MonsterSensesForTests(_WaysFromTheDen(), sounds), WorldTick(now), happened=UNWATCHED)
    return beast


def _sounds(*heard: tuple[SpotId, int]) -> SoundsThisTick:
    sounds = SoundsThisTick.start(WorldId("w"))
    for origin, level_at_den in heard:
        sounds.note(origin, SoundReach(levels={_DEN: SoundLevel(level_at_den)}), WorldTick(0), MadeByNoMonster())
    return sounds


def _sensed(sounds: SoundsThisTick) -> Monster:
    beast = _sleeping_beast()
    beast.sense(_DEN, MonsterSensesForTests(_WaysFromTheDen(), sounds), WorldTick(1), happened=UNWATCHED)
    return beast


class TestWhichSoundTheBeastFollows:
    """眠る獣 (loud 以上を聞く) が、聞いた音のうちどれを調べに行くかを保証する。"""

    def test_follows_the_loudest_of_two_sounds(self) -> None:
        """east から 80、west から 90 で届くと、大きい west を調べに行く。"""
        beast = _sensed(_sounds((_EAST, 80), (_WEST, 90)))

        assert beast.state() == Investigating(spot=_WEST, since=WorldTick(1))

    def test_follows_the_first_noted_of_two_equally_loud_sounds(self) -> None:
        """east と west から同じ 85 で届くと、先に帳簿に書かれた east を調べに行く。"""
        beast = _sensed(_sounds((_EAST, 85), (_WEST, 85)))

        assert beast.state() == Investigating(spot=_EAST, since=WorldTick(1))

    def test_sound_at_its_own_den_does_not_send_it_anywhere(self) -> None:
        """ねぐらで鳴った 90 の音だけを聞いても、調べに行かず眠ったまま。"""
        beast = _sensed(_sounds((_DEN, 90)))

        assert beast.state() == Resting()

    def test_sound_where_no_way_leads_does_not_wake_it(self) -> None:
        """道の無い場所 (cave) で鳴った 90 の音では起きない。"""
        beast = _sensed(_sounds((SpotId("cave"), 90)))

        assert beast.state() == Resting()


class TestStateChangesWhileAwake:
    """調べに行く・帰る獣が、音と道と時間で次の状態を決めることを保証する。"""

    def test_new_sound_while_investigating_turns_it_and_restarts_the_count(self) -> None:
        """east を調べに行った獣 (tick 1 から) が tick 3 に west から 90 を聞くと、west を tick 3 から調べに行く。"""
        beast = _sense(_beast(Investigating(_EAST, WorldTick(1))), _DEN, _sounds((_WEST, 90)), 3)

        assert beast.state() == Investigating(spot=_WEST, since=WorldTick(3))

    def test_investigating_where_no_way_leads_any_more_turns_home(self) -> None:
        """道の無くなった cave を調べに行く獣は、あきらめるまでの時間の前でも帰りはじめる。"""
        beast = _sense(_beast(Investigating(SpotId("cave"), WorldTick(1))), _EAST, _sounds(), 2)

        assert beast.state() == Returning()

    def test_returning_beast_ignores_sounds(self) -> None:
        """east から帰る途中の獣は、west から 90 を聞いても向かわず、帰るまま。"""
        beast = _sense(_beast(Returning()), _EAST, _sounds((_WEST, 90)), 2)

        assert beast.state() == Returning()

    def test_beast_on_the_way_does_not_decide_again(self) -> None:
        """移動の途中 (NotAtSpot) の眠る獣は、west から 90 を聞いても状態を変えず、その場にとどまる。"""
        beast = _sense(_sleeping_beast(), NotAtSpot(), _sounds((_WEST, 90)), 1)

        assert (
            beast.state(),
            beast.next_move(NotAtSpot(), MonsterSensesForTests(_WaysFromTheDen()), WorldTick(1)),
        ) == (Resting(), StayPut())

    def test_dead_beast_does_not_hear(self) -> None:
        """死んだ獣は、west から 90 を聞いても状態を変えず、動かない。"""
        beast = _sense(_beast(Resting(), hp=0), _DEN, _sounds((_WEST, 90)), 1)

        assert (beast.state(), beast.next_move(_DEN, MonsterSensesForTests(_WaysFromTheDen()), WorldTick(1))) == (
            Resting(),
            StayPut(),
        )


class TestFootstepsOfOtherBeasts:
    """獣は自分の鳴らした音を聞かないが、ほかの獣の足音は聞いて調べに行くことを保証する。"""

    def test_whisper_hearing_beast_follows_another_beasts_footsteps(self) -> None:
        """囁きまで聞く眠る獣は、ほかの獣 (beast_2) が east で鳴らし den に 45 で届いた足音で east を調べに行く。"""
        sounds = SoundsThisTick.start(WorldId("w"))
        sounds.note(_EAST, SoundReach(levels={_DEN: SoundLevel(45)}), WorldTick(0), MonsterId("beast_2"))
        beast = Monster.spawn(
            MonsterId("beast_1"),
            monster_spawn("beast", "den", territory=("den", "east", "west")),
            replace(monster_spec(), senses=MonsterSenses(sees_in_dark=True, hears_from=Loudness.WHISPER)),
            MonsterNumber(1),
            WorldTick(0),
        )

        _sense(beast, _DEN, sounds, 1)

        assert beast.state() == Investigating(spot=_EAST, since=WorldTick(1))

    def test_beast_does_not_follow_its_own_footsteps(self) -> None:
        """同じ足音を鳴らしたのが聞く獣 (beast_1) 自身なら、眠ったまま。"""
        sounds = SoundsThisTick.start(WorldId("w"))
        sounds.note(_EAST, SoundReach(levels={_DEN: SoundLevel(90)}), WorldTick(0), MonsterId("beast_1"))

        assert _sense(_sleeping_beast(), _DEN, sounds, 1).state() == Resting()


def _beast_in_den_and_east() -> Monster:
    return Monster.spawn(
        MonsterId("beast_1"),
        monster_spawn("beast", "den", territory=("den", "east")),
        monster_spec(),
        MonsterNumber(1),
        WorldTick(0),
    )


class TestBeastHearsOnlyWithinItsTerritory:
    """縄張りの外で鳴った音には、届いても調べに行かないことを保証する。"""

    def test_sound_outside_the_territory_does_not_wake_it(self) -> None:
        """縄張りがねぐらと east の獣は、縄張りの外の west から 90 で届いても眠ったままで、east から 80 で届けば east を調べに行く。"""
        outside = _sense(_beast_in_den_and_east(), _DEN, _sounds((_WEST, 90)), 1)
        inside = _sense(_beast_in_den_and_east(), _DEN, _sounds((_EAST, 80)), 1)

        assert (outside.state(), inside.state()) == (Resting(), Investigating(spot=_EAST, since=WorldTick(1)))
