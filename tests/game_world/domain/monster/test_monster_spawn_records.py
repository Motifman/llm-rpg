from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.exception.game_world_exception import RepeatedMementoKeyException
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterKillAlreadyNotedException
from ai_rpg_world.game_world.domain.monster import MonsterKill, MonsterSpawnRecords, MonsterSpawnRecordsMemento
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpawnId, PersonId, WorldId, WorldTick

_WORLD = WorldId("world")
_NORTH = MonsterSpawnId("north_beast")
_SOUTH = MonsterSpawnId("south_beast")


class TestMonsterSpawnRecords:
    """MonsterSpawnRecords が、倒された個体・倒した人・時刻を書き留め、湧きごとに倒されたかを答えることを保証する。"""

    def test_no_spawn_has_been_killed_at_start(self) -> None:
        """始まりの帳簿では、どの湧きも倒されていない。"""
        records = MonsterSpawnRecords.start(_WORLD)

        assert records.was_killed(_NORTH) is False

    def test_kill_marks_only_its_own_spawn(self) -> None:
        """北の湧きの個体が haru に倒されたと書くと、北の湧きは倒された、南の湧きは倒されていない、と答える。"""
        records = MonsterSpawnRecords.start(_WORLD)

        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        assert (records.was_killed(_NORTH), records.was_killed(_SOUTH)) == (True, False)

    def test_kill_keeps_who_killed_and_when(self) -> None:
        """書いた倒された記録は、個体・湧き・倒した人・時刻のまま memento に残る。"""
        records = MonsterSpawnRecords.start(_WORLD)

        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        assert records.memento().kills == (
            MonsterKill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5)),
        )

    def test_same_monster_cannot_be_killed_twice(self) -> None:
        """同じ個体の倒された記録を 2 回書こうとすると MonsterKillAlreadyNotedException を投げ、記録は 1 件のまま。"""
        records = MonsterSpawnRecords.start(_WORLD)
        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        with pytest.raises(MonsterKillAlreadyNotedException):
            records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("mio"), WorldTick(6))

        assert len(records.memento().kills) == 1

    def test_memento_listing_one_monster_killed_twice_is_refused(self) -> None:
        """同じ個体の倒された記録を 2 件持つ memento は作れず、RepeatedMementoKeyException を投げる (壊れた行を読み込ませない)。"""
        kill = MonsterKill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        with pytest.raises(RepeatedMementoKeyException):
            MonsterSpawnRecordsMemento(world_id=_WORLD, kills=(kill, kill))
