from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.exception.game_world_exception import MementoDoesNotMatchDesignException
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterAlreadyDeadException
from ai_rpg_world.game_world.domain.monster import (
    Chasing,
    Monster,
    MonsterDamagedEvent,
    MonsterDiedEvent,
    MonsterSpawnedEvent,
    MonsterStateChangedEvent,
    Resting,
)
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    HitPoints,
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.world_design_for_tests import nouns, spot

_HARU = PersonId("haru")
_NORTH = monster_spawn("north_beast", "north_shaft")


def _beast(max_hp: int = 60) -> Monster:
    beast = Monster.spawn(
        MonsterId("north_beast_1"), _NORTH, monster_spec(max_hp=max_hp), MonsterNumber(1), WorldTick(0)
    )
    beast.clear_events()
    return beast


def _declared(max_hp: int = 60) -> DeclaredNouns:
    return nouns(spots=(spot("north_shaft"),), monster_specs=(monster_spec(max_hp=max_hp),), monster_spawns=(_NORTH,))


class TestSpawn:
    """Monster.spawn が、湧いたばかりの個体を HP 満タン・休んでいる状態で作り、湧いたことをイベントにためることを保証する。"""

    def test_spawned_monster_has_full_hp_and_rests(self) -> None:
        """HP 60 の種類から湧いた個体は、HP 60/60 で、休んでいて (Resting)、死んでいない。"""
        beast = Monster.spawn(MonsterId("north_beast_1"), _NORTH, monster_spec(), MonsterNumber(1), WorldTick(0))

        assert (beast.health(), beast.state(), beast.is_dead()) == (HitPoints(60, 60), Resting(), False)

    def test_spawning_records_a_spawned_event(self) -> None:
        """湧くと、個体・種類・湧き・時刻を持つ MonsterSpawnedEvent が 1 つたまる。"""
        beast = Monster.spawn(MonsterId("north_beast_1"), _NORTH, monster_spec(), MonsterNumber(1), WorldTick(3))

        (event,) = beast.get_events()
        assert isinstance(event, MonsterSpawnedEvent)
        assert (event.monster, event.spec, event.spawn, event.at) == (
            MonsterId("north_beast_1"),
            MonsterSpecId("mine_beast"),
            MonsterSpawnId("north_beast"),
            WorldTick(3),
        )

    def test_monster_stands_as_its_body_and_rests_at_its_home(self) -> None:
        """個体の居る者としての体は MonsterBody(自分の ID) で、ねぐらは湧きの home (北の坑道)。"""
        beast = _beast()

        assert (beast.body(), beast.home()) == (MonsterBody(MonsterId("north_beast_1")), SpotId("north_shaft"))


class TestTakeDamage:
    """Monster.take_damage が HP を減らし、0 になったら死んだことを、打った人とともにイベントにすることを保証する。"""

    def test_damage_lowers_hp_and_records_who_struck(self) -> None:
        """HP 60 の個体が haru に 15 の痛手を受けると、HP は 45/60 になり、MonsterDamagedEvent に前後の HP と haru が残り、続けて haru を追う状態への MonsterStateChangedEvent が出る。死にはしない。"""
        beast = _beast()

        beast.take_damage(Damage(15), _HARU, WorldTick(2))

        event, changed = beast.get_events()
        assert isinstance(changed, MonsterStateChangedEvent)
        assert changed.after == Chasing(prey=_HARU)
        assert isinstance(event, MonsterDamagedEvent)
        assert (event.hp_before, event.hp_after, event.by, event.at) == (
            HitPoints(60, 60),
            HitPoints(45, 60),
            _HARU,
            WorldTick(2),
        )
        assert (beast.health(), beast.is_dead()) == (HitPoints(45, 60), False)

    def test_fourth_blow_of_fifteen_kills_a_beast_of_sixty(self) -> None:
        """HP 60 の個体は 15 の痛手を 3 回受けても生きていて、4 回目で死に、MonsterDiedEvent に倒した人 haru と時刻が残る。"""
        beast = _beast()
        for tick in range(3):
            beast.take_damage(Damage(15), _HARU, WorldTick(tick))
        assert not beast.is_dead()
        beast.clear_events()

        beast.take_damage(Damage(15), _HARU, WorldTick(3))

        died = [event for event in beast.get_events() if isinstance(event, MonsterDiedEvent)]
        assert [(event.monster, event.spawn, event.killed_by, event.at) for event in died] == [
            (MonsterId("north_beast_1"), MonsterSpawnId("north_beast"), _HARU, WorldTick(3))
        ]
        assert (beast.health(), beast.is_dead()) == (HitPoints(0, 60), True)

    def test_damage_beyond_the_remaining_hp_stops_at_zero(self) -> None:
        """HP 10 の個体が 15 の痛手を受けると、HP は負にならず 0/10 で止まり、死ぬ。"""
        beast = _beast(max_hp=10)

        beast.take_damage(Damage(15), _HARU, WorldTick(0))

        assert (beast.health(), beast.is_dead()) == (HitPoints(0, 10), True)

    def test_dead_monster_refuses_more_damage(self) -> None:
        """死んだ個体に痛手を与えようとすると MonsterAlreadyDeadException を投げ、イベントはたまらない。"""
        beast = _beast(max_hp=10)
        beast.take_damage(Damage(15), _HARU, WorldTick(0))
        beast.clear_events()

        with pytest.raises(MonsterAlreadyDeadException):
            beast.take_damage(Damage(15), _HARU, WorldTick(1))

        assert beast.get_events() == []


class TestAllAtWorldStart:
    """Monster.all_at_world_start が、宣言された湧きの数だけ個体を作り、ID と番号を決めることを保証する。"""

    def test_each_spawn_brings_its_count_with_ids_from_spawn_and_index(self) -> None:
        """北の湧き 1 匹・南の湧き 2 匹を宣言すると、north_beast_1、south_beast_1、south_beast_2 の 3 匹が、それぞれの湧きのねぐらに湧く。"""
        declared = nouns(
            spots=(spot("north_shaft"), spot("south_shaft")),
            monster_specs=(monster_spec(),),
            monster_spawns=(_NORTH, monster_spawn("south_beast", "south_shaft", count=2)),
        )

        monsters = Monster.all_at_world_start(declared, WorldTick(0))

        assert [(monster.monster_id.value, monster.home().value) for monster in monsters] == [
            ("north_beast_1", "north_shaft"),
            ("south_beast_1", "south_shaft"),
            ("south_beast_2", "south_shaft"),
        ]

    def test_numbers_count_up_within_a_kind_across_spawns(self) -> None:
        """同じ種類の湧きが 2 つ (1 匹と 2 匹) あれば番号は湧きをまたいで 1・2・3 と続き、別の種類の個体は 1 から数える。"""
        declared = nouns(
            spots=(spot("north_shaft"), spot("south_shaft")),
            monster_specs=(monster_spec(), monster_spec("wild_dog")),
            monster_spawns=(
                _NORTH,
                monster_spawn("dogs", "north_shaft", spec="wild_dog"),
                monster_spawn("south_beast", "south_shaft", count=2),
            ),
        )

        monsters = Monster.all_at_world_start(declared, WorldTick(0))

        assert [(monster.monster_id.value, monster.memento().number.value) for monster in monsters] == [
            ("north_beast_1", 1),
            ("dogs_1", 1),
            ("south_beast_1", 2),
            ("south_beast_2", 3),
        ]


class TestCalled:
    """Monster.called が、同じ種類の獣が世界に何匹いるかで、呼び名に番号を付けるかを決めることを保証する。"""

    def test_only_one_of_its_kind_is_called_by_the_kind_name(self) -> None:
        """種類の獣が世界に 1 匹だけなら、番号を付けず種類の呼び名で呼ぶ。"""
        declared = _declared()
        (beast,) = Monster.all_at_world_start(declared, WorldTick(0))

        assert beast.called(declared).text == "mine_beast の呼び名"

    def test_one_of_several_of_its_kind_is_called_with_its_number(self) -> None:
        """同じ種類の湧きが 1 匹と 2 匹で計 3 匹なら、どの個体も「呼び名 (番号)」で呼び、1 匹だけの別の種類は番号を付けない。"""
        declared = nouns(
            spots=(spot("north_shaft"), spot("south_shaft")),
            monster_specs=(monster_spec(), monster_spec("wild_dog")),
            monster_spawns=(
                _NORTH,
                monster_spawn("dogs", "north_shaft", spec="wild_dog"),
                monster_spawn("south_beast", "south_shaft", count=2),
            ),
        )

        monsters = Monster.all_at_world_start(declared, WorldTick(0))

        assert [monster.called(declared).text for monster in monsters] == [
            "mine_beast の呼び名 (1)",
            "wild_dog の呼び名",
            "mine_beast の呼び名 (2)",
            "mine_beast の呼び名 (3)",
        ]


class TestFromMemento:
    """Monster.from_memento が保存した個体を作り直し、宣言と食い違う memento を断ることを保証する。"""

    def test_damaged_monster_is_rebuilt_with_the_same_memento(self) -> None:
        """痛手を受けた個体の memento から作り直すと、同じ memento を返し、作り直しではイベントが出ない。"""
        beast = _beast()
        beast.take_damage(Damage(15), _HARU, WorldTick(1))

        rebuilt = Monster.from_memento(beast.memento(), _declared())

        assert (rebuilt.memento(), rebuilt.get_events()) == (beast.memento(), [])

    def test_memento_whose_max_hp_differs_from_the_kind_is_refused(self) -> None:
        """最大 HP 60 で保存した個体を、最大 HP 80 と宣言した種類で作り直そうとすると MementoDoesNotMatchDesignException を投げる。"""
        memento = _beast().memento()

        with pytest.raises(MementoDoesNotMatchDesignException):
            Monster.from_memento(memento, _declared(max_hp=80))

    def test_memento_whose_spawn_now_brings_another_kind_is_refused(self) -> None:
        """坑道の獣として保存した個体を、湧きの種類が野犬に変わった宣言で作り直そうとすると MementoDoesNotMatchDesignException を投げる。"""
        memento = _beast().memento()
        dogs = replace(_NORTH, spec=MonsterSpecId("wild_dog"))
        declared = nouns(
            spots=(spot("north_shaft"),),
            monster_specs=(monster_spec(), monster_spec("wild_dog")),
            monster_spawns=(dogs,),
        )

        with pytest.raises(MementoDoesNotMatchDesignException):
            Monster.from_memento(memento, declared)
