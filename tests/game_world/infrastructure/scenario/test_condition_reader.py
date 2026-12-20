from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.condition.argument_condition import ArgumentEqualsCondition
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition, NotCondition
from ai_rpg_world.game_world.domain.condition.flag_conditions import FlagIsRaisedCondition
from ai_rpg_world.game_world.domain.condition.monster_conditions import MonsterKilledCondition
from ai_rpg_world.game_world.domain.condition.person_conditions import HasItemCondition, IsInSectionCondition
from ai_rpg_world.game_world.domain.condition.spot_is_lit_condition import SpotIsLitCondition
from ai_rpg_world.game_world.domain.condition.subject import Actor, EachPerson, NamedPerson
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    CountStateKind,
    CountValue,
    FlagStateKind,
    FlagValue,
    ObjectStateKeyDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.exception.world_design_exception import UnknownNameFlaw
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    FlagId,
    MonsterSpawnId,
    ObjectId,
    SpotId,
    StateKeyId,
)
from ai_rpg_world.game_world.infrastructure.scenario.condition_reader import ConditionReader
from ai_rpg_world.game_world.infrastructure.scenario.declared_names import DeclaredNames
from ai_rpg_world.game_world.infrastructure.scenario.scenario_layout import YamlPath
from ai_rpg_world.game_world.infrastructure.scenario.scenario_origins import ScenarioOrigins
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document
from ai_rpg_world.game_world.infrastructure.scenario.yaml_node import Unreadable, YamlNode
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.world_design_for_tests import character, item_spec, nouns, obj, section, spot

GENERATOR = FlagDeclaration(FlagId("generator_running"), initially_raised=False)
DEPARTED = FlagDeclaration(FlagId("lift_departed"), initially_raised=False)
LIFT_PANEL = replace(
    obj("lift_panel", "lift_landing"),
    state_keys=(
        ObjectStateKeyDeclaration(ObjectId("lift_panel"), StateKeyId("powered"), FlagStateKind(), FlagValue(False)),
        ObjectStateKeyDeclaration(ObjectId("lift_panel"), StateKeyId("turns"), CountStateKind(), CountValue(Count(0))),
    ),
)
NOUNS = nouns(
    flags=(GENERATOR, DEPARTED),
    spots=(spot("lift_landing"),),
    objects=(LIFT_PANEL,),
    item_specs=(item_spec("lift_key"),),
    sections=(section("cage", "lift_landing"),),
    characters=(character("haru", "lift_landing"),),
)
AT = YamlPath.root() / "spots" / "lift_landing" / "objects" / "lift_panel" / "interactions" / "start_lift"


def _read(text: str) -> object:
    reader = ConditionReader(DeclaredNames(NOUNS, frozenset(), ScenarioOrigins()), lambda: "・")
    return reader.read(YamlNode(read_yaml_document(text).value, AT / "precondition"))


class TestConditionNode:
    """ConditionReader が、種類を鍵にした地図の節を条件の型に読むことを保証する。"""

    def test_reads_precondition_written_in_the_format_document(self) -> None:
        """scenario_format.md の操作盤の前提の形を、条件の木と各節の断りの文に読む。"""
        condition = _read(
            "all_of:\n"
            "  - not: { flag_is_raised: lift_departed }\n"
            "    failure_text: 籠はもう上がってしまった。\n"
            "  - has_item: { who: actor, item_spec: lift_key, count: 1 }\n"
            "  - flag_is_raised: generator_running\n"
            "failure_text: 昇降機は動かなかった。\n"
        )

        assert condition == AllOfCondition(
            children=(
                NotCondition(
                    child=FlagIsRaisedCondition(DEPARTED, NoText()),
                    failure_text=TextWithUnassignedPeople("籠はもう上がってしまった。"),
                ),
                HasItemCondition(Actor(), NOUNS.item_spec("lift_key", AT.location()), Count(1), NoText()),
                FlagIsRaisedCondition(GENERATOR, NoText()),
            ),
            failure_text=TextWithUnassignedPeople("昇降機は動かなかった。"),
        )

    def test_single_field_may_be_written_directly_or_by_name(self) -> None:
        """欄が 1 つだけの種類は、値に直接書いても、欄の名前を書いても同じ条件になる。"""
        assert _read("flag_is_raised: lift_departed") == _read("flag_is_raised: { flag: lift_departed }")

    def test_expected_text_of_argument_equals_is_read_without_surrounding_whitespace(self) -> None:
        """argument_equals の expected に前後の空白を付けて「 1907 」と書くと、エージェントの書いた値と同じく前後を削った「1907」として読む。"""
        condition = _read('argument_equals: { argument: code, expected: " 1907 " }')

        assert isinstance(condition, ArgumentEqualsCondition)
        assert condition.expected == TextArgumentValue("1907")
        assert condition.expected.text == "1907"

    def test_named_person_is_read_as_subject(self) -> None:
        """主語は actor などの語のほか、{ named: <登場人物> } で名指しの人を書ける。"""
        condition = _read("is_in_section: { who: { named: haru }, section: cage }")

        assert isinstance(condition, IsInSectionCondition)
        assert isinstance(condition.who, NamedPerson)

    def test_each_person_is_read_as_subject(self) -> None:
        """each_person は EachPerson の主語になる。"""
        condition = _read("is_in_section: { who: each_person, section: cage }")

        assert isinstance(condition, IsInSectionCondition) and condition.who == EachPerson()

    @pytest.mark.parametrize(
        "text",
        [
            "flag_is_raised: lift_departed\nhas_item: { who: actor, item_spec: lift_key, count: 1 }\n",
            "failure_text: 動かなかった。\n",
        ],
    )
    def test_node_without_exactly_one_kind_is_unreadable_at_the_node(self, text: str) -> None:
        """種類の鍵が 2 つある節も 0 個の節も、その節の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read(text)

        assert raised.value.flaw.location == DesignLocation(
            "object", "lift_panel", "interactions.start_lift.precondition"
        )

    def test_unknown_kind_is_unreadable_at_the_kind(self) -> None:
        """知らない種類の鍵は、その鍵の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read("flag_raised: lift_departed")

        assert raised.value.flaw.location.field == "interactions.start_lift.precondition.flag_raised"

    def test_missing_field_inside_kind_is_unreadable_not_key_error(self) -> None:
        """種類の中の必須の欄が欠けていても、素の KeyError ではなく Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read("has_item: { who: actor, item_spec: lift_key }")

        assert raised.value.flaw.location.field == "interactions.start_lift.precondition.has_item.count"


class TestConditionsOnStateKeysOfAnotherKind:
    """物の状態の鍵を数や在庫として見る条件が、種類に合わない鍵を指すと、その条件の場所で Unreadable になることを保証する。"""

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("object_count_at_least: { key: lift_panel.powered, count: 1 }", "object_count_at_least"),
            (
                "object_count_greater_than: { key: lift_panel.powered, other: lift_panel.turns }",
                "object_count_greater_than",
            ),
            (
                "object_count_greater_than: { key: lift_panel.turns, other: lift_panel.powered }",
                "object_count_greater_than",
            ),
            ("object_stock_at_least: { key: lift_panel.powered, amount: 1 }", "object_stock_at_least"),
        ],
    )
    def test_flag_key_read_as_count_or_stock_is_unreadable_at_the_condition(self, text: str, kind: str) -> None:
        """旗の鍵 (操作盤の通電) を数や在庫として見る条件は、素のドメイン例外ではなく、その条件の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read(text)

        assert raised.value.flaw.location.field == f"interactions.start_lift.precondition.{kind}"


class TestMonsterKilled:
    """ConditionReader が「倒されたら」(monster_killed) を、宣言された湧きを指す MonsterKilledCondition に読むことを保証する。"""

    _BEAST_NOUNS = nouns(
        spots=(spot("north_shaft"),),
        monster_specs=(monster_spec(),),
        monster_spawns=(monster_spawn("north_beast", "north_shaft"),),
    )

    def _read(self, text: str) -> object:
        reader = ConditionReader(DeclaredNames(self._BEAST_NOUNS, frozenset(), ScenarioOrigins()), lambda: "・")
        return reader.read(YamlNode(read_yaml_document(text).value, AT / "precondition"))

    def test_spawn_written_by_name_is_read(self) -> None:
        """monster_killed: north_beast は、north_beast の湧きが倒されたかを見る条件になる。"""
        condition = self._read("monster_killed: north_beast\n")

        assert condition == MonsterKilledCondition(
            spawn=self._BEAST_NOUNS.monster_spawn_of(MonsterSpawnId("north_beast")), failure_text=NoText()
        )

    def test_undeclared_spawn_is_unreadable(self) -> None:
        """宣言に無い湧き south_beast を書くと、名前の無い宣言 (UnknownNameFlaw) として断る。"""
        with pytest.raises(UnknownNameFlaw):
            self._read("monster_killed: south_beast\n")


class TestSpotIsLit:
    """ConditionReader が「場所が明るければ」(spot_is_lit) を、宣言された場所を指す SpotIsLitCondition に読むことを保証する。"""

    def test_spot_written_by_name_is_read(self) -> None:
        """spot_is_lit: lift_landing は、乗り場の今の明るさを見る条件になる。"""
        condition = _read("spot_is_lit: lift_landing\n")

        assert condition == SpotIsLitCondition(spot=NOUNS.spot_of(SpotId("lift_landing")), failure_text=NoText())

    def test_undeclared_spot_is_unreadable(self) -> None:
        """宣言に無い場所 engine_room を書くと、名前の無い宣言 (UnknownNameFlaw) として断る。"""
        with pytest.raises(UnknownNameFlaw):
            _read("spot_is_lit: engine_room\n")
