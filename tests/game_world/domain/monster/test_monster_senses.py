"""Monster.sense が、音の帳簿のどの音で調べに行くかを決めることを、ねぐら (den) と隣の 2 か所 (east、west) だけの道で保証する。"""

from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import Investigating, Monster, Resting
from ai_rpg_world.game_world.domain.sound import SoundLevel, SoundReach, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterNumber, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import NoRoute, Route
from tests.game_world.domain.whereabouts._builders import path
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_DEN, _EAST, _WEST = SpotId("den"), SpotId("east"), SpotId("west")
_WAYS = {_EAST: path("den_east", "den", "east", ticks=1), _WEST: path("den_west", "den", "west", ticks=1)}


@final
class _WaysFromTheDen:
    def route(self, start: SpotId, destination: SpotId) -> Route | NoRoute:
        # WorldDesign.route と同じく、出発した場所へも、隣を回って戻る道を返す
        if destination == _DEN:
            return Route(start=start, passages=(_WAYS[_EAST], _WAYS[_EAST]))
        if destination not in _WAYS:
            return NoRoute()
        return Route(start=start, passages=(_WAYS[destination],))


def _sleeping_beast() -> Monster:
    return Monster.spawn(
        MonsterId("beast_1"), monster_spawn("beast", "den"), monster_spec(), MonsterNumber(1), WorldTick(0)
    )


def _sounds(*heard: tuple[SpotId, int]) -> SoundsThisTick:
    sounds = SoundsThisTick.start(WorldId("w"))
    for origin, level_at_den in heard:
        sounds.note(origin, SoundReach(levels={_DEN: SoundLevel(level_at_den)}), WorldTick(0))
    return sounds


def _sensed(sounds: SoundsThisTick) -> Monster:
    beast = _sleeping_beast()
    beast.sense(_DEN, sounds, world_rules_for_tests().hearing, _WaysFromTheDen(), WorldTick(1))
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
