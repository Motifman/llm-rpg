from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.condition.flag_conditions import FlagIsRaisedCondition
from ai_rpg_world.game_world.domain.declaration.monster import (
    Hostile,
    MonsterAttack,
    MonsterDrop,
    MonsterSenses,
    MonsterSpawnDeclaration,
    MonsterSpecDeclaration,
    NeverFlees,
    NoStatusEffectFromAttack,
    StatusEffectFromAttack,
)
from ai_rpg_world.game_world.domain.declaration.verb.monster_presence_declaration import AlwaysPresent
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    DescriptionText,
    DisplayName,
    HitPoints,
    ItemSpecId,
    MonsterSpawnId,
    MonsterSpecId,
    Probability,
    Rate,
    SpotId,
    StatusEffectType,
    Ticks,
)
from tests.game_world.infrastructure.scenario.test_scenario_loader import _LIFT_LANDING, _flaws, _load, _mine
from tests.game_world.infrastructure.scenario.test_status_effect_declarations import _VENOM

_SHAFTS = """  north_shaft:
    name: 北の坑道
    description: 北へ延びる狭い坑道。
    atmosphere: { lighting: pitch_dark }
  south_shaft:
    name: 南の坑道
    description: 南へ下る坑道。
    atmosphere: { lighting: pitch_dark }
  middle_fork:
    name: 中層の分岐
    description: 坑道が三つに分かれる所。
    atmosphere: { lighting: pitch_dark }
"""

_MINE_BEAST = """monster_kinds:
  mine_beast:
    name: 坑道の獣
    description: 坑道の闇に棲みついた、熊ほどの大きさの獣。
    max_hp: 60
    attack: { damage: 15, every: 1 }
    senses: { sees_in_dark: true, hears_from: loud }
    temperament: hostile
    flees_below: never
    gives_up_after: 4
monster_spawns:
  north_beast: { kind: mine_beast, count: 1, home: north_shaft, territory: [north_shaft, middle_fork] }
  south_beast: { kind: mine_beast, count: 1, home: south_shaft, territory: [south_shaft, middle_fork] }
  deep_beast: { kind: mine_beast, count: 1, home: middle_fork, territory: [middle_fork, north_shaft, south_shaft] }
"""


_SHAFT_PASSAGES = """  north_fork: { name: 北の坑道と分岐の道, description: 北の坑道から分岐へ続く道。, ends: [north_shaft, middle_fork], travel_ticks: 1 }
  south_fork: { name: 南の坑道と分岐の道, description: 南の坑道から分岐へ続く道。, ends: [south_shaft, middle_fork], travel_ticks: 1 }
"""


def _with_beasts(beasts: str = _MINE_BEAST) -> str:
    return _LIFT_LANDING.replace("passages:\n", _SHAFTS + "passages:\n" + _SHAFT_PASSAGES, 1) + beasts


def _spawn_flaw_locations(tmp_path: Path, old: str, new: str) -> list[DesignLocation]:
    beasts = _MINE_BEAST.replace(old, new, 1)
    assert beasts != _MINE_BEAST
    return [flaw.location for flaw in _flaws(tmp_path, _with_beasts(beasts))]


class TestReadingTheMineBeast:
    """load_scenario が monster_kinds と monster_spawns を、獣の種類と湧きの宣言として設計図に入れることを保証する。"""

    def test_mine_beast_kind_carries_the_numbers_written_for_it(self, tmp_path: Path) -> None:
        """坑道の獣は、HP 60、毎 tick 1 人に痛手 15、夜目あり、loud 以上を聞く、Hostile、逃げない、4 tick であきらめる、歩き回らない、落とす物なし、の種類として引ける。"""
        design = _load(tmp_path, _with_beasts()).design

        assert design.nouns.monster_spec_of(MonsterSpecId("mine_beast")) == MonsterSpecDeclaration(
            monster_spec_id=MonsterSpecId("mine_beast"),
            name=DisplayName("坑道の獣"),
            description=DescriptionText("坑道の闇に棲みついた、熊ほどの大きさの獣。"),
            max_hp=HitPoints(60, 60),
            attack=MonsterAttack(damage=Damage(15), every=Ticks(1)),
            senses=MonsterSenses(sees_in_dark=True, hears_from=Loudness.LOUD),
            temperament=Hostile(),
            flees_below=NeverFlees(),
            gives_up_after=Ticks(4),
            drops=(),
        )

    def test_three_spawns_each_rest_in_their_own_lair(self, tmp_path: Path) -> None:
        """北の坑道・南の坑道・中層の分岐をねぐらにした、坑道の獣 1 匹ずつの湧きが 3 つ、書いた順に引ける。"""
        design = _load(tmp_path, _with_beasts()).design

        assert design.nouns.all_monster_spawns() == (
            MonsterSpawnDeclaration(
                spawn_id=MonsterSpawnId("north_beast"),
                spec=MonsterSpecId("mine_beast"),
                count=Count(1),
                home=SpotId("north_shaft"),
                territory=(SpotId("north_shaft"), SpotId("middle_fork")),
            ),
            MonsterSpawnDeclaration(
                spawn_id=MonsterSpawnId("south_beast"),
                spec=MonsterSpecId("mine_beast"),
                count=Count(1),
                home=SpotId("south_shaft"),
                territory=(SpotId("south_shaft"), SpotId("middle_fork")),
            ),
            MonsterSpawnDeclaration(
                spawn_id=MonsterSpawnId("deep_beast"),
                spec=MonsterSpecId("mine_beast"),
                count=Count(1),
                home=SpotId("middle_fork"),
                territory=(SpotId("middle_fork"), SpotId("north_shaft"), SpotId("south_shaft")),
            ),
        )

    def test_flee_ratio_and_drops_are_read_with_drop_chance_defaulting_to_one(self, tmp_path: Path) -> None:
        """flees_below に 0.3 と書けばその割合で逃げ、chance を書かない落とす物は必ず落とす (1) として読む。"""
        beasts = _MINE_BEAST.replace("    flees_below: never\n", "    flees_below: 0.3\n", 1).replace(
            "    gives_up_after: 4\n",
            "    gives_up_after: 4\n    drops:\n      - { item_spec: lift_key, count: 1 }\n"
            "      - { item_spec: lift_key, count: 2, chance: 0.5 }\n",
            1,
        )

        spec = _load(tmp_path, _with_beasts(beasts)).design.nouns.monster_spec_of(MonsterSpecId("mine_beast"))

        assert (spec.flees_below, spec.drops) == (
            Rate(0.3),
            (
                MonsterDrop(item_spec=ItemSpecId("lift_key"), count=Count(1), chance=Probability(1.0)),
                MonsterDrop(item_spec=ItemSpecId("lift_key"), count=Count(2), chance=Probability(0.5)),
            ),
        )

    def test_scenario_without_monsters_declares_no_spawns(self, tmp_path: Path) -> None:
        """monster_kinds と monster_spawns を書かないシナリオは、そのまま読め、湧きは 1 つも無い。"""
        assert _load(tmp_path).design.nouns.all_monster_spawns() == ()


class TestMonsterDeclarationFlaws:
    """獣の種類と湧きの宣言の誤りが、誤りごとにその欄の DesignFlaw になることを保証する。"""

    def test_wander_chance_is_no_longer_a_field_and_says_to_delete_it(self, tmp_path: Path) -> None:
        """獣の種類に wander_chance を書くと、mine_beast の wander_chance に DesignFlaw が 1 件だけ出て、理由は獣がまだ歩き回らないので行を消すよう言う (#2504)。"""
        beasts = _MINE_BEAST.replace("    gives_up_after: 4\n", "    gives_up_after: 4\n    wander_chance: 0\n", 1)

        (flaw,) = _flaws(tmp_path, _with_beasts(beasts))

        assert (flaw.location, "do not wander" in flaw.reason, "Delete the line" in flaw.reason) == (
            _mine("monster_kind", "mine_beast", "wander_chance"),
            True,
            True,
        )

    def test_home_outside_the_territory_is_a_flaw_at_home(self, tmp_path: Path) -> None:
        """north_beast のねぐらを縄張りに無い south_shaft にすると、north_beast の home の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, "home: north_shaft", "home: south_shaft")

        assert locations == [_mine("monster_spawn", "north_beast", "home")]

    def test_empty_territory_is_a_flaw_at_territory(self, tmp_path: Path) -> None:
        """north_beast の縄張りを空にすると、north_beast の territory の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, "territory: [north_shaft, middle_fork]", "territory: []")

        assert locations == [_mine("monster_spawn", "north_beast", "territory")]

    def test_undeclared_spot_in_the_territory_is_a_flaw_at_that_spot(self, tmp_path: Path) -> None:
        """north_beast の縄張りの 2 つ目を宣言に無い場所にすると、territory[1] の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, "[north_shaft, middle_fork]", "[north_shaft, east_shaft]")

        assert locations == [_mine("monster_spawn", "north_beast", "territory[1]")]

    def test_territory_spot_not_joined_to_home_by_passages_inside_it_is_a_flaw_at_that_spot(
        self, tmp_path: Path
    ) -> None:
        """north_beast の縄張りに、north_shaft と通路でつながらない lift_landing を足すと、territory[2] の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(
            tmp_path, "[north_shaft, middle_fork]", "[north_shaft, middle_fork, lift_landing]"
        )

        assert locations == [_mine("monster_spawn", "north_beast", "territory[2]")]

    def test_territory_reached_only_through_a_spot_outside_it_is_a_flaw(self, tmp_path: Path) -> None:
        """south_beast の縄張りを south_shaft と north_shaft にすると、2 つは縄張りの外の middle_fork を通らないとつながらないので、territory[1] の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, "[south_shaft, middle_fork]", "[south_shaft, north_shaft]")

        assert locations == [_mine("monster_spawn", "south_beast", "territory[1]")]

    def test_territory_spot_left_only_one_way_is_a_flaw_for_each_beast_that_cannot_go_and_come_back(
        self, tmp_path: Path
    ) -> None:
        """北の坑道から分岐への通路を一方通行にすると、ねぐらへ戻れない分岐を縄張りに持つ north_beast の territory[1] と、ねぐらの分岐から行けない北の坑道を縄張りに持つ deep_beast の territory[1] が DesignFlaw になる。"""
        one_way = _with_beasts().replace(
            "ends: [north_shaft, middle_fork], travel_ticks: 1 }",
            "ends: [north_shaft, middle_fork], travel_ticks: 1, two_way: false }",
        )

        locations = [flaw.location for flaw in _flaws(tmp_path, one_way)]

        assert locations == [
            _mine("monster_spawn", "north_beast", "territory[1]"),
            _mine("monster_spawn", "deep_beast", "territory[1]"),
        ]

    def test_territory_joined_only_by_a_passage_for_people_is_a_flaw(self, tmp_path: Path) -> None:
        """北の坑道と分岐をつなぐ通路に、鍵を持つ人だけが通れる条件を付けると、獣はそこを通れないので、north_beast と deep_beast の territory[1] が DesignFlaw になる。"""
        people_only = _with_beasts().replace(
            "ends: [north_shaft, middle_fork], travel_ticks: 1 }",
            "ends: [north_shaft, middle_fork], travel_ticks: 1, condition: { has_item: { who: actor, item_spec: lift_key, count: 1 }, failure_text: 鍵が無かった。 } }",
        )

        locations = [flaw.location for flaw in _flaws(tmp_path, people_only)]

        assert locations == [
            _mine("monster_spawn", "north_beast", "territory[1]"),
            _mine("monster_spawn", "deep_beast", "territory[1]"),
        ]

    def test_undeclared_kind_is_a_flaw_at_kind(self, tmp_path: Path) -> None:
        """north_beast の種類を宣言に無い cave_bear にすると、north_beast の kind の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, "kind: mine_beast", "kind: cave_bear")

        assert locations == [_mine("monster_spawn", "north_beast", "kind")]

    def test_undeclared_item_spec_in_the_drops_is_a_flaw_at_that_drop(self, tmp_path: Path) -> None:
        """坑道の獣が宣言に無い品物 beast_fang を落とすと書くと、drops[0].item_spec の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(
            tmp_path,
            "    gives_up_after: 4\n",
            "    gives_up_after: 4\n    drops: [{ item_spec: beast_fang, count: 1 }]\n",
        )

        assert locations == [_mine("monster_kind", "mine_beast", "drops[0].item_spec")]

    def test_second_kind_named_the_same_is_a_flaw_at_its_name(self, tmp_path: Path) -> None:
        """坑道の獣と同じ呼び名「坑道の獣」の種類 cave_beast を足すと、あとに書いた cave_beast の name の DesignFlaw になる。"""
        kinds, spawns = _MINE_BEAST.split("monster_spawns:")
        cave_beast = kinds.removeprefix("monster_kinds:\n").replace("  mine_beast:", "  cave_beast:", 1)
        beasts = kinds + cave_beast + "monster_spawns:" + spawns

        locations = [flaw.location for flaw in _flaws(tmp_path, _with_beasts(beasts))]

        assert locations == [_mine("monster_kind", "cave_beast", "name")]

    @pytest.mark.parametrize(
        ("old", "new", "field"),
        [
            ("attack: { damage: 15, every: 1 }", "attack: { damage: 15, every: 0 }", "attack"),
            ("hears_from: loud", "hears_from: roar", "senses.hears_from"),
            ("temperament: hostile", "temperament: angry", "temperament"),
            ("flees_below: never", "flees_below: 1.5", "flees_below"),
        ],
    )
    def test_unreadable_value_is_a_flaw_at_its_field(self, tmp_path: Path, old: str, new: str, field: str) -> None:
        """襲う間隔 0、知らない音の大きさ、知らない気性、1 を超える逃げる割合は、その欄の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, old, new)

        assert locations == [_mine("monster_kind", "mine_beast", field)]

    def test_drop_of_zero_items_is_a_flaw_at_that_drop(self, tmp_path: Path) -> None:
        """坑道の獣が鍵を 0 個落とすと書くと、落とす物の無い行として drops[0] の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(
            tmp_path,
            "    gives_up_after: 4\n",
            "    gives_up_after: 4\n    drops: [{ item_spec: lift_key, count: 0 }]\n",
        )

        assert locations == [_mine("monster_kind", "mine_beast", "drops[0]")]

    def test_kind_dropping_an_unreadable_item_adds_no_flaw_of_its_own(self, tmp_path: Path) -> None:
        """落とす物の鍵が読めない宣言のとき、誤りは鍵の欄の 1 件だけで、それを落とす坑道の獣の誤りは重ねない。"""
        beasts = _MINE_BEAST.replace(
            "    gives_up_after: 4\n", "    gives_up_after: 4\n    drops: [{ item_spec: lift_key, count: 1 }]\n", 1
        )
        text = _with_beasts(beasts).replace(
            "  lift_key: { name: 昇降機の鍵, description: 小さな真鍮の鍵。 }",
            "  lift_key: { name: 昇降機の鍵, description: 小さな真鍮の鍵。, hands_needed: many }",
            1,
        )

        locations = [flaw.location for flaw in _flaws(tmp_path, text)]

        assert [location.declaration for location in locations] == ["item_spec"]

    def test_spawn_roaming_an_unreadable_spot_adds_no_flaw_of_its_own(self, tmp_path: Path) -> None:
        """縄張りに入れた中層の分岐の宣言が読めないとき、誤りは中層の分岐の 1 件だけで、そこを縄張りにする湧きの誤りは重ねない。"""
        text = _with_beasts().replace(
            "    description: 坑道が三つに分かれる所。\n    atmosphere: { lighting: pitch_dark }\n",
            "    description: 坑道が三つに分かれる所。\n    atmosphere: { lighting: bogus }\n",
            1,
        )

        locations = [flaw.location for flaw in _flaws(tmp_path, text)]

        assert [location.declaration for location in locations] == ["spot"]

    def test_spawn_of_zero_is_a_flaw_at_the_spawn(self, tmp_path: Path) -> None:
        """north_beast の count を 0 にすると、湧きが 1 匹もいない宣言として north_beast の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(
            tmp_path, "kind: mine_beast, count: 1, home: north", "kind: mine_beast, count: 0, home: north"
        )

        assert locations == [_mine("monster_spawn", "north_beast", "")]


_NORTH_HOME = "home: north_shaft, territory: [north_shaft, middle_fork]"


class TestReadingPresentWhile:
    """load_scenario が湧きの present_while を、世界の状態だけで決まる条件として設計図に入れることを保証する。"""

    def test_written_condition_belongs_to_its_own_spawn(self, tmp_path: Path) -> None:
        """north_beast にだけ「発電機が回っているあいだ」と書くと、その条件が north_beast から引け、書かなかった south_beast はいつもいる。"""
        beasts = _MINE_BEAST.replace(
            _NORTH_HOME, _NORTH_HOME + ", present_while: { flag_is_raised: generator_running }", 1
        )

        design = _load(tmp_path, _with_beasts(beasts)).design

        written = design.presence_of(MonsterSpawnId("north_beast")).present_while
        assert isinstance(written, FlagIsRaisedCondition)
        assert written.flag.flag_id.value == "generator_running"
        assert design.presence_of(MonsterSpawnId("south_beast")).present_while == AlwaysPresent()

    @pytest.mark.parametrize(
        "condition",
        [
            "{ chance: 0.5 }",
            "{ is_at_spot: { who: actor, spot: north_shaft } }",
            "{ time_of_day_is: night }",
        ],
    )
    def test_condition_not_settled_by_the_world_alone_is_a_flaw(self, tmp_path: Path, condition: str) -> None:
        """くじ、行為をした人を読む条件、この世界に無い時間帯の条件は、どれも north_beast の present_while の DesignFlaw になる。"""
        locations = _spawn_flaw_locations(tmp_path, _NORTH_HOME, f"{_NORTH_HOME}, present_while: {condition}")

        assert locations == [_mine("monster_spawn", "north_beast", "present_while")]


_ATTACK = "attack: { damage: 15, every: 1 }"


def _attack_adding(written: str) -> str:
    return _MINE_BEAST.replace(_ATTACK, f"attack: {{ damage: 15, every: 1, add_status_effect: {{ {written} }} }}", 1)


class TestReadingStatusEffectFromAttack:
    """load_scenario が monster_kinds.attack の add_status_effect を、攻撃で付く状態の宣言として読み、直すべき所を書いた場所で言って断ることを保証する (D2651)。"""

    def test_attack_carries_the_status_effect_its_length_and_chance(self, tmp_path: Path) -> None:
        """6 割の見込みで 8 tick の毒が付く、と書くと、その 3 つを攻撃が持つ。"""
        beasts = _attack_adding("status_effect: venom, ticks: 8, chance: 0.6")

        spec = _load(tmp_path, _with_beasts(beasts) + _VENOM).design.nouns.monster_spec_of(MonsterSpecId("mine_beast"))

        assert spec.attack.status_effect == StatusEffectFromAttack(
            status_effect=StatusEffectType("venom"), ticks=Ticks(8), chance=Probability(0.6)
        )

    def test_attack_without_it_adds_nothing(self, tmp_path: Path) -> None:
        """add_status_effect を書かない攻撃は、何の状態も付けない攻撃として読む。"""
        spec = _load(tmp_path, _with_beasts()).design.nouns.monster_spec_of(MonsterSpecId("mine_beast"))

        assert spec.attack.status_effect == NoStatusEffectFromAttack()

    @pytest.mark.parametrize(
        ("written", "field"),
        [
            ("status_effect: frost, ticks: 8, chance: 0.6", ".status_effect"),
            ("status_effect: venom, ticks: 1, chance: 0.6", ""),
            ("status_effect: venom, ticks: 8, chance: 1.5", ".chance"),
            ("status_effect: venom, ticks: 8", ".chance"),
            ("status_effect: venom, chance: 0.6", ".ticks"),
        ],
        ids=["undeclared", "one_tick", "chance_above_one", "no_chance", "no_ticks"],
    )
    def test_unusable_one_is_a_flaw_where_it_is_written(self, tmp_path: Path, written: str, field: str) -> None:
        """宣言に無い状態、1 tick だけの長さ、1 を超える見込み、見込みや長さの書き忘れは、坑道の獣の attack.add_status_effect の DesignFlaw になる。"""
        (flaw,) = _flaws(tmp_path, _with_beasts(_attack_adding(written)) + _VENOM)

        assert flaw.location == _mine("monster_kind", "mine_beast", f"attack.add_status_effect{field}")

    def test_pointing_at_an_unreadable_status_effect_adds_no_flaw_of_its_own(self, tmp_path: Path) -> None:
        """付く毒の宣言が読めないとき、誤りは毒の 1 件だけで、それを付ける坑道の獣の誤りは重ねない。"""
        beasts = _attack_adding("status_effect: venom, ticks: 8, chance: 0.6")
        unreadable = _VENOM.replace("damage_per_tick: 2", "damage_per_tick: 0")

        (flaw,) = _flaws(tmp_path, _with_beasts(beasts) + unreadable)

        assert flaw.location == _mine("status_effect", "venom", "damage_per_tick")
