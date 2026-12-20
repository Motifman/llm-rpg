from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import LookingAround
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition, NotCondition
from ai_rpg_world.game_world.domain.condition.flag_conditions import FlagIsRaisedCondition
from ai_rpg_world.game_world.domain.condition.object_state_conditions import ObjectValueIsCondition
from ai_rpg_world.game_world.domain.condition.person_conditions import (
    IsInSectionCondition,
)
from ai_rpg_world.game_world.domain.declaration.character.group_declaration import MembershipVisibility
from ai_rpg_world.game_world.domain.declaration.object_and_item import Lasts, ObjectDeclaration
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_value import ChoiceName, ChoiceValue
from ai_rpg_world.game_world.domain.declaration.spot import SpotDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather import DayPhaseName
from ai_rpg_world.game_world.domain.declaration.verb import HappeningDeclaration, ObjectLooksDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.effect.combined_effects import ConditionalEffect, ForEveryoneEffect, SequenceEffect
from ai_rpg_world.game_world.domain.effect.flag_effects import LowerFlagEffect
from ai_rpg_world.game_world.domain.effect.membership_and_outcome_effects import SetOutcomeEffect
from ai_rpg_world.game_world.domain.objects_and_items.object_state import ObjectState
from ai_rpg_world.game_world.domain.person import PersonVitals
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Capacity,
    Count,
    DescriptionText,
    HitPoints,
    MonsterSpecId,
    ObjectId,
    PersonId,
    SpotId,
    Ticks,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario
from tests.game_world.support.world_design_for_tests import lasting
from tests.game_world.support.world_in_memory import world_in_memory

_MINE_VILLAGE = Path(__file__).parents[4] / "data" / "scenarios" / "mine_village_v2.yaml"


@pytest.fixture(scope="module")
def mine_village() -> LoadedScenario:
    return load_scenario(_MINE_VILLAGE)


def _happening(loaded: LoadedScenario, name: str) -> HappeningDeclaration:
    (happening,) = (h for h in loaded.design.happenings() if h.happening_id.value == name)
    return happening


def _outcome_by_cage(step: object) -> tuple[str, bool]:
    assert isinstance(step, ForEveryoneEffect)
    assert isinstance(step.effect, SetOutcomeEffect)
    where = step.people.where
    assert isinstance(where, AllOfCondition)
    cage_conditions: list[tuple[IsInSectionCondition, bool]] = []
    for child in where.children:
        if isinstance(child, IsInSectionCondition):
            cage_conditions.append((child, True))
        elif isinstance(child, NotCondition) and isinstance(child.child, IsInSectionCondition):
            cage_conditions.append((child.child, False))
    ((cage_condition, inside),) = cage_conditions
    assert cage_condition.section.section_id.value == "cage"
    return step.effect.outcome.outcome_id.value, inside


class TestMineVillageLoads:
    """廃坑の山村の新しい形式 (mine_village_v2.yaml) が、読み込みにそのまま通ることを保証する。"""

    def test_loads_into_world_design_without_flaws_or_warnings(self, mine_village: LoadedScenario) -> None:
        """読み込むと DesignFlaw を出さずに WorldDesign になり、書き忘れた知覚の文を埋めた DesignWarning も残らない。"""
        assert mine_village.warnings == ()

    def test_two_pairs_start_at_their_own_entrances(self, mine_village: LoadedScenario) -> None:
        """ハルとミオは北の竪坑口、ゲンとサヨは南の横坑口から始まり、4 人とも Being に渡す人柄と、入るときに渡す文を持つ。"""
        starts = {person.person: person.spawn_spot.spot_id for person in mine_village.design.initial_world().people}

        assert starts == {
            PersonId("haru"): SpotId("north_shaft_head"),
            PersonId("mio"): SpotId("north_shaft_head"),
            PersonId("gen"): SpotId("south_adit_mouth"),
            PersonId("sayo"): SpotId("south_adit_mouth"),
        }
        assert set(mine_village.beings) == set(starts)
        assert set(mine_village.briefings) == set(starts)


class TestPersonaApartFromBriefing:
    """廃坑の山村の登場人物が、人柄と、この世界での立場・目的を分けて持つことを保証する (D2222、D2227)。"""

    def test_gen_persona_has_name_first_person_and_speech(self, mine_village: LoadedScenario) -> None:
        """ゲンの人柄は、名前「ゲン」・一人称「俺」・話し方「ぶっきらぼうな常体」を欄ごとに持ち、金庫の番号を含まない。"""
        gen = mine_village.beings[PersonId("gen")]

        assert (gen["name"], gen["first_person"], gen["speech"]) == ("ゲン", "俺", "ぶっきらぼうな常体")
        assert "1907" not in repr(dict(gen))

    def test_gen_briefing_holds_safe_number_and_objective(self, mine_village: LoadedScenario) -> None:
        """ゲンの briefings は、金庫の番号 1907 を知っていることと、サヨと二人で外へ出る目的を持つ。"""
        briefing = mine_village.briefings[PersonId("gen")]

        assert "1907" in briefing.known_facts.text
        assert briefing.objective == "サヨと二人そろって、坑道の奥の昇降機で外へ出る。"

    def test_no_persona_mentions_other_people_or_places_of_this_world(self, mine_village: LoadedScenario) -> None:
        """4 人の人柄の欄 (name を除く) は、登場人物の名前・この世界の場所の名前・「この」を含まない。それらは known_facts に書く。"""
        names = {str(being["name"]) for being in mine_village.beings.values()}
        spots = {spot.name.text for spot in mine_village.design.nouns.all_spots()}
        words = names | spots | {"この"}

        mentions = {
            (str(being["name"]), word)
            for being in mine_village.beings.values()
            for key, value in being.items()
            if key != "name"
            for word in words
            if word in repr(value)
        }

        assert mentions == set()

    def test_premises_are_left_empty_like_the_old_run(self, mine_village: LoadedScenario) -> None:
        """山村 v2 は前提の欄を書かない。古い run の【世界の前提】には題名と概要しかなく、同じ文にするため (D2268-5)。"""
        assert mine_village.design.introduction.premises is None


class TestLiftCage:
    """昇降機の籠が、乗った印の品物や人の属性ではなく、乗り場の区画として宣言されていることを保証する。"""

    def test_cage_holds_three_and_only_it_reaches_the_panel(self, mine_village: LoadedScenario) -> None:
        """乗り場の区画は籠 1 つで定員 3、操作盤は籠の中からしか届かず、昇降機を動かす操作は操作盤にしか無い。"""
        design = mine_village.design
        (cage,) = design.nouns.sections_at(SpotId("lift_landing"))

        assert (cage.section_id.value, cage.capacity, cage.reachable_objects) == (
            "cage",
            Capacity(3),
            (ObjectId("lift_panel"),),
        )
        assert [i.interaction_id.value for i in design.interactions_on_object(ObjectId("lift_panel"))] == ["start_lift"]
        assert design.interactions_on_object(ObjectId("lift")) == ()

    def test_lift_leaving_rescues_the_cage_and_strands_the_rest(self, mine_village: LoadedScenario) -> None:
        """籠が上がった旗が立つと 1 回だけ起きる出来事が、籠の中の人を救出、籠の外の人を取り残されたにする。"""
        lift_leaves = _happening(mine_village, "lift_leaves")

        assert lift_leaves.once is True
        assert isinstance(lift_leaves.condition, FlagIsRaisedCondition)
        assert lift_leaves.condition.flag.flag_id.value == "lift_departed"
        assert isinstance(lift_leaves.effect, SequenceEffect)
        assert [_outcome_by_cage(step) for step in lift_leaves.effect.steps] == [
            ("rescued", True),
            ("stranded", False),
        ]


class TestGeneratorCable:
    """機械室の発電機の説明が、発電機から坑道へ延びるケーブルを書くことを保証する (#2381)。"""

    def test_generator_description_shows_its_cable(self, mine_village: LoadedScenario) -> None:
        """発電機の説明の終わりに「脇の端子から太い黒いケーブルが出て、壁を這って坑道へ延びている。」がある。"""
        generator = mine_village.design.nouns.object_of(ObjectId("generator"))

        assert generator.description.text.endswith("脇の端子から太い黒いケーブルが出て、壁を這って坑道へ延びている。")


class TestTeams:
    """2 組の所属が、本人にだけ分かる分け方として宣言されていることを保証する。"""

    def test_each_pair_belongs_to_its_own_self_only_team(self, mine_village: LoadedScenario) -> None:
        """所属の分け方は SELF_ONLY で変わらず、北の 2 人はチーム北、南の 2 人はチーム南に入って始まる。"""
        people = mine_village.design.initial_world().people
        groups = {person.person: [group.group_id.value for group in person.groups] for person in people}
        (grouping,) = {group.grouping for person in people for group in person.groups}

        assert (grouping.visibility, grouping.changes) == (MembershipVisibility.SELF_ONLY, False)
        assert groups == {
            PersonId("haru"): ["team_north"],
            PersonId("mio"): ["team_north"],
            PersonId("gen"): ["team_south"],
            PersonId("sayo"): ["team_south"],
        }


class TestMineBeasts:
    """廃坑の山村 v2 が、坑道の獣を北の坑道・南の坑道・中層の分岐に 1 匹ずつ、坑道の中だけを縄張りにして置くことを保証する。"""

    def test_three_beasts_rest_in_the_three_dens_with_territories_inside_the_mine(
        self, mine_village: LoadedScenario
    ) -> None:
        """湧きは北・南・中層の 3 つで、ねぐらは north_tunnel・south_tunnel・mid_junction、縄張りは前の物音の区画のとおりで、地上の場所を含まない。"""
        spawns = {
            spawn.spawn_id.value: (
                spawn.spec.value,
                spawn.count.value,
                spawn.home.value,
                [s.value for s in spawn.territory],
            )
            for spawn in mine_village.design.nouns.all_monster_spawns()
        }

        assert spawns == {
            "north_beast": ("mine_beast", 1, "north_tunnel", ["north_shaft_bottom", "north_tunnel", "miners_rest"]),
            "south_beast": ("mine_beast", 1, "south_tunnel", ["south_tunnel", "south_adit_end", "tool_store"]),
            "deep_beast": (
                "mine_beast",
                1,
                "mid_junction",
                ["mid_junction", "machine_room", "gas_chamber", "lower_shortcut", "timber_passage", "lift_landing"],
            ),
        }

    def test_beasts_growl_and_sniff_in_the_words_of_this_village(self, mine_village: LoadedScenario) -> None:
        """どの生き物にも通る共通の文ではなく、山村が上書きした獣の文 (唸り声・重い足音・嗅ぎ回る) が使われ、書かなかった欄 (襲う音の大きさ、去る様子) は共通の文のまま残る。"""
        perceptions = mine_village.design.monster_perceptions_of(MonsterSpecId("mine_beast"))
        attacked, appeared = perceptions.attacked.sound, perceptions.appeared.sound

        assert isinstance(attacked, SoundDeclaration) and isinstance(appeared, SoundDeclaration)
        assert attacked.clear.template == "獣の唸り声と、何かがぶつかる鈍い音がした。"
        assert attacked.loudness == Loudness.LOUD
        assert appeared.clear.template == "重い足音が近づいてきた。"
        assert mine_village.design.monster_doing.investigating == DescriptionText("辺りを嗅ぎ回っている")
        assert mine_village.design.monster_doing.returning == DescriptionText("去ろうとしている")

    def test_no_flag_or_happening_of_the_old_beast_remains(self, mine_village: LoadedScenario) -> None:
        """出来事で書いた獣と物音の仕掛け (beast_*・noise_* のフラグ・出来事・物) は 1 つも残っていない。"""
        flags = [flag.flag_id.value for flag in mine_village.design.nouns.all_flags()]
        happenings = [happening.happening_id.value for happening in mine_village.design.happenings()]
        objects = [obj.object_id.value for obj in mine_village.design.nouns.all_objects()]

        assert [name for name in flags + happenings + objects if name.startswith(("beast_", "noise_"))] == []


class TestPumpDrains:
    """排水ポンプが、弁の先の水門が開いているあいだは水を引かないことを保証する。"""

    def test_pump_lowers_a_flood_only_while_its_gate_is_closed(self, mine_village: LoadedScenario) -> None:
        """弁の一・二・三はそれぞれ南の出入り口・下層の近道・北の出入り口の水を、水門 A・C・B が閉じているときだけ引かせる。"""
        pump_drains = _happening(mine_village, "pump_drains")
        assert isinstance(pump_drains.effect, SequenceEffect)

        drains: dict[str, tuple[str, str]] = {}
        for step in pump_drains.effect.steps:
            if not isinstance(step, ConditionalEffect):
                continue
            assert isinstance(step.condition, AllOfCondition)
            assert isinstance(step.then, LowerFlagEffect)
            (mark,) = [c for c in step.condition.children if isinstance(c, ObjectValueIsCondition)]
            (gate,) = [
                c.child
                for c in step.condition.children
                if isinstance(c, NotCondition) and isinstance(c.child, FlagIsRaisedCondition)
            ]
            assert isinstance(gate, FlagIsRaisedCondition)
            assert isinstance(mark.value, ChoiceValue)
            drains[mark.value.choice.value] = (gate.flag.flag_id.value, step.then.flag.flag_id.value)

        assert drains == {
            "one": ("gate_a_open", "flooded_south_entry"),
            "two": ("gate_c_open", "flooded_shortcut"),
            "three": ("gate_b_open", "flooded_north_entry"),
        }


_START = WorldTick(0)


def _object(loaded: LoadedScenario, name: str) -> ObjectDeclaration:
    return loaded.design.nouns.object(name, DesignLocation("object", name, ""))


def _looks(loaded: LoadedScenario, name: str) -> ObjectLooksDeclaration:
    return loaded.design.looks_of(ObjectId(name))


def _world_with(loaded: LoadedScenario, *raised: str, states: tuple[ObjectState, ...] = ()) -> WorldSession:
    nouns = loaded.design.nouns
    a_world = world_in_memory(
        world=WorldId("mine_village"),
        spots=nouns.all_spots(),
        objects=tuple(nouns.object_of(state.object_id) for state in states),
        object_states=states,
    )
    for name in raised:
        a_world.aggregates().flags().raise_flag(
            loaded.design.nouns.flag(name, DesignLocation("flag", name, "")), LookingAround(_START)
        )
    return a_world


class TestObjectLooks:
    """廃坑の山村の物が、v1 の state_display と同じ文で、いまの状態ごとの見え方を持つことを保証する。"""

    @pytest.mark.parametrize(
        ("name", "flag", "raised_text", "lowered_text"),
        [
            ("office_safe", "safe_opened", "扉が開いていて、中は空だ", "扉は固く閉じている"),
            ("gate_a", "gate_a_open", "開いていて、水の流れる音がする", "閉じている"),
            ("gate_b", "gate_b_open", "開いていて、水の流れる音がする", "閉じている"),
            ("gate_c", "gate_c_open", "開いていて、水の流れる音がする", "閉じている"),
            ("old_timber", "timber_felled", "倒れて、崩れた岩が道を埋めている", "傾きながらも天井を支えている"),
            ("lift", "lift_departed", "籠はもう上がってしまった", "籠は乗り場に止まっている"),
        ],
    )
    def test_look_follows_the_world_flag(
        self, mine_village: LoadedScenario, name: str, flag: str, raised_text: str, lowered_text: str
    ) -> None:
        """旗が立っているときと立っていないときで、物の見え方が v1 の 2 つの文に分かれる。"""
        looks = _looks(mine_village, name)

        raised = looks.look_now(_world_with(mine_village, flag).facts())
        lowered = looks.look_now(_world_with(mine_village).facts())

        assert (raised, lowered) == (DescriptionText(raised_text), DescriptionText(lowered_text))

    @pytest.mark.parametrize(
        ("fuel", "text"),
        [
            (0, "燃料計の針は空を指している"),
            *((n, f"燃料計の針は{n}つ目の目盛りを指している") for n in range(1, 8)),
        ],
    )
    def test_fuel_gauge_text_changes_with_each_amount(self, mine_village: LoadedScenario, fuel: int, text: str) -> None:
        """発電機の燃料が 0 から 7 のどれかのとき、燃料計の文はその量の目盛りを言う。"""
        generator = _object(mine_village, "generator")
        (fuel_key,) = generator.state_keys
        state = ObjectState.from_declaration(generator, _START)
        state.add_to_count(fuel_key, Count(fuel))

        look = _looks(mine_village, "generator").look_now(_world_with(mine_village, states=(state,)).facts())

        assert look == DescriptionText(text)

    @pytest.mark.parametrize(
        ("mark", "text"),
        [("one", "一の目盛りを指している"), ("two", "二の目盛りを指している"), ("three", "三の目盛りを指している")],
    )
    def test_valve_text_follows_its_mark(self, mine_village: LoadedScenario, mark: str, text: str) -> None:
        """切り替え弁の目盛りが一・二・三のどれかのとき、その目盛りを指している文になる。"""
        valve = _object(mine_village, "valve")
        (mark_key,) = valve.state_keys
        state = ObjectState.from_declaration(valve, _START)
        state.set(mark_key, ChoiceValue(ChoiceName(mark)), _START)

        look = _looks(mine_village, "valve").look_now(_world_with(mine_village, states=(state,)).facts())

        assert look == DescriptionText(text)


class TestLightsBurnOut:
    """カンテラの灯とたいまつが、決まった tick の一斉の出来事ではなく、品物ごとの持つ時間で燃え尽きることを保証する。"""

    @pytest.mark.parametrize(
        ("item_spec", "lasts"),
        [
            ("lamp_flame", lasting(16, "カンテラの灯が燃え尽きた。")),
            (
                "torch",
                lasting(24, "火が燃え尽き、手もとには焦げた棒だけが残った。"),
            ),
        ],
    )
    def test_light_lasts_its_own_ticks_with_the_v1_text(
        self, mine_village: LoadedScenario, item_spec: str, lasts: Lasts
    ) -> None:
        """灯は 16 tick、たいまつは 24 tick の Lasts を持ち、燃え尽きた文は v1 の event_removal_message と同じになる。"""
        declared = mine_village.design.nouns.item_spec(item_spec, DesignLocation("item_spec", item_spec, "lasts"))

        assert declared.lasts == lasts

    def test_no_happening_burns_lights_out_all_at_once(self, mine_village: LoadedScenario) -> None:
        """燃え尽きの出来事 lamp_flames_burn_out と torches_burn_out は宣言に無い。"""
        names = {happening.happening_id.value for happening in mine_village.design.happenings()}

        assert names.isdisjoint({"lamp_flames_burn_out", "torches_burn_out"})


class TestDayPhaseAudiences:
    """廃坑の山村 v2 の時間帯の知らせが、空の様子を書いた朝・昼・夜は屋外の場所にいる人にだけ、夜明け前は起きている全員に届くことを保証する。"""

    @pytest.mark.parametrize("phase", ["morning", "noon", "night"])
    def test_sky_phases_reach_exactly_the_people_at_outdoor_spots(
        self, mine_village: LoadedScenario, phase: str
    ) -> None:
        """場所ごとに 1 人ずつ立たせると、朝・昼・夜の知らせは、outdoor: true の場所に立つ人だけに届く。"""
        world, standing_at = _one_person_at_each_spot(mine_village)

        addressees = mine_village.design.day_night.phase_named(DayPhaseName(phase)).addressees(world.facts(), _START)

        outdoors = {person for person, spot in standing_at.items() if spot.atmosphere.outdoor}
        assert outdoors
        assert addressees == outdoors

    def test_predawn_reaches_everyone_awake(self, mine_village: LoadedScenario) -> None:
        """夜明け前の知らせは audience を書いていないので、坑道の中を含め、どの場所に立つ人にも届く。"""
        world, standing_at = _one_person_at_each_spot(mine_village)

        addressees = mine_village.design.day_night.phase_named(DayPhaseName("predawn")).addressees(
            world.facts(), _START
        )

        assert addressees == set(standing_at)


def _one_person_at_each_spot(loaded: LoadedScenario) -> tuple[WorldSession, dict[PersonId, SpotDeclaration]]:
    spots = loaded.design.nouns.all_spots()
    standing_at = {PersonId(f"at_{spot.spot_id.value}"): spot for spot in spots}
    world = world_in_memory(
        world=WorldId("mine_village"),
        people=tuple(standing_at),
        spots=spots,
        vitals=tuple(PersonVitals.start(person, HitPoints(current=10, maximum=10)) for person in standing_at),
    )
    for person, spot in standing_at.items():
        world.aggregates().whereabouts().place(PersonBody(person), spot)
    return world, standing_at
