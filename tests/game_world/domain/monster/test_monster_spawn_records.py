from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.exception.action_exception import UndeclaredNounException
from ai_rpg_world.game_world.domain.exception.game_world_exception import RepeatedMementoKeyException
from ai_rpg_world.game_world.domain.exception.monster_exception import (
    MonsterKillAlreadyNotedException,
    MonsterNeverSpawnedException,
    MonsterSpawnAlreadyInWorldException,
)
from ai_rpg_world.game_world.domain.lighting import Lighting, NoLightNoted
from ai_rpg_world.game_world.domain.monster import (
    MonsterInLight,
    MonsterKill,
    MonsterSpawnRecords,
    MonsterSpawnRecordsMemento,
    SpawnedMonster,
)
from ai_rpg_world.game_world.domain.value_object import (
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.world_design_for_tests import nouns, spot

_WORLD = WorldId("world")
_NORTH = MonsterSpawnId("north_beast")
_SOUTH = MonsterSpawnId("south_beast")


def _with_the_north_beast() -> MonsterSpawnRecords:
    records = MonsterSpawnRecords.start(_WORLD)
    north = monster_spawn("north_beast", "den", spec="beast")
    records.note_spawned(north)
    return records


class TestMonsterSpawnRecords:
    """MonsterSpawnRecords が、倒された個体・倒した人・時刻を書き留め、湧きごとに倒されたかを答えることを保証する。"""

    def test_no_spawn_has_been_killed_at_start(self) -> None:
        """始まりの帳簿では、どの湧きも倒されていない。"""
        records = MonsterSpawnRecords.start(_WORLD)

        assert records.was_killed(_NORTH) is False

    def test_kill_marks_only_its_own_spawn(self) -> None:
        """北の湧きの個体が haru に倒されたと書くと、北の湧きは倒された、南の湧きは倒されていない、と答える。"""
        records = _with_the_north_beast()

        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        assert (records.was_killed(_NORTH), records.was_killed(_SOUTH)) == (True, False)

    def test_kill_keeps_who_killed_and_when(self) -> None:
        """書いた倒された記録は、個体・湧き・倒した人・時刻のまま memento に残る。"""
        records = _with_the_north_beast()

        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        assert records.memento().kills == (
            MonsterKill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5)),
        )

    def test_same_monster_cannot_be_killed_twice(self) -> None:
        """同じ個体の倒された記録を 2 回書こうとすると MonsterKillAlreadyNotedException を投げ、記録は 1 件のまま。"""
        records = _with_the_north_beast()
        records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        with pytest.raises(MonsterKillAlreadyNotedException):
            records.note_kill(MonsterId("north_beast_1"), _NORTH, PersonId("mio"), WorldTick(6))

        assert len(records.memento().kills) == 1

    def test_memento_listing_one_monster_killed_twice_is_refused(self) -> None:
        """同じ個体の倒された記録を 2 件持つ memento は作れず、RepeatedMementoKeyException を投げる (壊れた行を読み込ませない)。"""
        kill = MonsterKill(MonsterId("north_beast_1"), _NORTH, PersonId("haru"), WorldTick(5))

        with pytest.raises(RepeatedMementoKeyException):
            MonsterSpawnRecordsMemento(world_id=_WORLD, spawned=(), kills=(kill, kill), in_light=())

    def test_monster_that_never_spawned_cannot_be_noted_killed(self) -> None:
        """一度も湧いていない個体の倒された記録を書こうとすると MonsterNeverSpawnedException を投げ、記録は増えない。"""
        records = _with_the_north_beast()

        with pytest.raises(MonsterNeverSpawnedException):
            records.note_kill(MonsterId("south_beast_1"), _SOUTH, PersonId("haru"), WorldTick(5))

        assert records.memento().kills == ()

    @pytest.mark.parametrize(("monster", "spawn"), [("south_beast_1", _SOUTH), ("north_beast_1", _SOUTH)])
    def test_memento_listing_a_kill_of_one_that_never_spawned_is_refused(
        self, monster: str, spawn: MonsterSpawnId
    ) -> None:
        """湧いていない個体や、別の湧きから湧いたことになっている個体の倒された記録を持つ memento は作れず、MonsterNeverSpawnedException を投げる。"""
        spawned = _with_the_north_beast().memento().spawned
        kill = MonsterKill(MonsterId(monster), spawn, PersonId("haru"), WorldTick(5))

        with pytest.raises(MonsterNeverSpawnedException):
            MonsterSpawnRecordsMemento(world_id=_WORLD, spawned=spawned, kills=(kill,), in_light=())

    def test_light_is_answered_only_for_the_spot_it_was_noted_at(self) -> None:
        """北の獣が暗い den にいると控えると、den での明るさには DARK と答え、控えたあとに着いた forest と、控えの無い個体には NoLightNoted と答える。"""
        records = _with_the_north_beast()
        beast, den = MonsterId("north_beast_1"), SpotId("den")

        records.note_light((MonsterInLight(beast, den, Lighting.DARK),))

        assert records.light_noted(beast, den) is Lighting.DARK
        assert records.light_noted(beast, SpotId("forest")) == NoLightNoted()
        assert records.light_noted(MonsterId("south_beast_1"), den) == NoLightNoted()

    def test_memento_noting_the_light_of_one_monster_twice_is_refused(self) -> None:
        """同じ個体の明るさを 2 つ持つ memento は作れず、RepeatedMementoKeyException を投げる。"""
        noted = MonsterInLight(MonsterId("north_beast_1"), SpotId("den"), Lighting.DARK)

        with pytest.raises(RepeatedMementoKeyException):
            MonsterSpawnRecordsMemento(world_id=_WORLD, spawned=(), kills=(), in_light=(noted, noted))

    def test_light_noted_at_an_undeclared_spot_is_not_restored(self) -> None:
        """宣言に無い場所 ruins の明るさを持つ memento から帳簿を戻そうとすると、UndeclaredNounException を投げる。"""
        noted = MonsterInLight(MonsterId("north_beast_1"), SpotId("ruins"), Lighting.DARK)
        memento = MonsterSpawnRecordsMemento(world_id=_WORLD, spawned=(), kills=(), in_light=(noted,))

        with pytest.raises(UndeclaredNounException):
            MonsterSpawnRecords.from_memento(memento, _declared())


_DOGS = monster_spawn("night_dogs", "forest", spec="wild_dog", count=2)
_DEN_DOG = monster_spawn("den_dog", "den", spec="wild_dog")
_CRAB = monster_spawn("crab", "den", spec="crab")


def _declared() -> DeclaredNouns:
    return nouns(
        spots=(spot("forest"), spot("den")),
        monster_specs=(monster_spec("wild_dog"), monster_spec("crab")),
        monster_spawns=(_DOGS, _DEN_DOG, _CRAB),
    )


def _ids(monsters: tuple[MonsterId, ...]) -> list[str]:
    return [monster.value for monster in monsters]


class TestSpawnedMonsters:
    """MonsterSpawnRecords が、湧いた個体に湧きの中の続きの番号で ID を決め、どの個体が世界にいるかを答えることを保証する。"""

    def test_spawn_brings_its_count_of_monsters_into_the_world(self) -> None:
        """2 匹の野犬の湧きを湧いたと書くと、night_dogs_1 と night_dogs_2 が世界にいて、ほかの湧きはいない。"""
        records = MonsterSpawnRecords.start(_WORLD)

        records.note_spawned(_DOGS)

        assert _ids(records.in_world()) == ["night_dogs_1", "night_dogs_2"]
        assert (records.is_in_world(_DOGS.spawn_id), records.is_in_world(_CRAB.spawn_id)) == (True, False)

    def test_spawning_again_after_leaving_continues_the_numbers(self) -> None:
        """2 匹が世界を離れてからもう一度湧くと、次の個体は night_dogs_3 と night_dogs_4 で、離れた 2 匹は世界にいない。"""
        records = MonsterSpawnRecords.start(_WORLD)
        records.note_spawned(_DOGS)
        records.note_left(_DOGS.spawn_id)
        left = records.in_world()

        records.note_spawned(_DOGS)

        assert (left, _ids(records.in_world())) == ((), ["night_dogs_3", "night_dogs_4"])

    def test_number_counts_the_same_kind_in_the_order_they_spawned(self) -> None:
        """野犬 2 匹、カニ、別の湧きの野犬の順に湧くと、番号は野犬が 1・2・3、カニが 1 になり、世界を離れた個体の番号も変わらない。"""
        records = MonsterSpawnRecords.start(_WORLD)
        for spawn in (_DOGS, _CRAB, _DEN_DOG):
            records.note_spawned(spawn)
        records.note_left(_DOGS.spawn_id)

        numbers = [
            records.number_of(MonsterId(name), _declared()).value
            for name in ("night_dogs_1", "night_dogs_2", "crab_1", "den_dog_1")
        ]

        assert numbers == [1, 2, 1, 3]

    def test_spawn_already_in_the_world_cannot_spawn_again(self) -> None:
        """世界にいる湧きをもう一度湧いたと書こうとすると MonsterSpawnAlreadyInWorldException を投げ、個体は増えない。"""
        records = MonsterSpawnRecords.start(_WORLD)
        records.note_spawned(_DOGS)

        with pytest.raises(MonsterSpawnAlreadyInWorldException):
            records.note_spawned(_DOGS)

        assert len(records.in_world()) == 2

    def test_memento_listing_one_monster_spawned_twice_is_refused(self) -> None:
        """同じ個体が 2 度湧いた memento は作れず、RepeatedMementoKeyException を投げる。"""
        dog = SpawnedMonster(MonsterId("night_dogs_1"), _DOGS.spawn_id, in_world=True)

        with pytest.raises(RepeatedMementoKeyException):
            MonsterSpawnRecordsMemento(world_id=_WORLD, spawned=(dog, dog), kills=(), in_light=())
