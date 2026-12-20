from __future__ import annotations

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.person_conditions import IsAtSpotCondition
from ai_rpg_world.game_world.domain.condition.subject import EachPerson
from ai_rpg_world.game_world.domain.condition.world_value_reads import (
    NoTextWhenEmpty,
    ObjectValue,
    PeopleCount,
    PeopleNames,
    TextWhenEmpty,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    ChoiceName,
    ChoiceStateKind,
    ChoiceValue,
    CountStateKind,
    CountValue,
    FlagStateKind,
    FlagValue,
    NothingWritten,
    ObjectAppearance,
    ObjectDeclaration,
    ObjectStateKeyDeclaration,
    StateValue,
    StockStateKind,
    StockValue,
    TextBody,
    WrittenTextStateKind,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_kind import NoRefill, StateKind
from ai_rpg_world.game_world.domain.exception.condition_exception import (
    ObjectValueWithoutWordsException,
    PeopleNamesPlaceholderException,
    TextWhenEmptyBlankException,
    TextWhenEmptyMissingException,
    TextWhenEmptyNeverShownException,
)
from ai_rpg_world.game_world.domain.objects_and_items import ObjectState
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    DescriptionText,
    DisplayName,
    ObjectId,
    SpotId,
    StateKeyId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.game_world.domain.condition._builders import ALICE, BOB, WORLD, vitals
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.world_design_for_tests import spot
from tests.game_world.support.world_in_memory import world_in_memory

_BY_ALICE = ActionAttemptForTests(actor_id=ALICE)


def _key(key: str, kind: StateKind, initial: StateValue) -> ObjectStateKeyDeclaration:
    return ObjectStateKeyDeclaration(object_id=ObjectId("roster"), key=StateKeyId(key), kind=kind, initial=initial)


_NOTE = _key("note", WrittenTextStateKind(), NothingWritten())
_CHECKS = _key("checks", CountStateKind(), CountValue(Count(3)))
_FUEL = _key("fuel", StockStateKind(capacity=Count(5), refills_every=NoRefill()), StockValue(Count(4)))
_SIGNED = _key("signed", FlagStateKind(), FlagValue(raised=False))
_SHIFT = _key(
    "shift", ChoiceStateKind(choices=(ChoiceName("day"), ChoiceName("night"))), ChoiceValue(ChoiceName("day"))
)
_ROSTER = ObjectDeclaration(
    object_id=ObjectId("roster"),
    spot_id=SpotId("hall"),
    name=DisplayName("当番表"),
    description=DescriptionText("当番表がある"),
    appearance=ObjectAppearance(seen_in_dark=False, hidden_until_revealed=False),
    state_keys=(_NOTE, _CHECKS, _FUEL, _SIGNED, _SHIFT),
)
_HALL = spot("hall")
_ENGINE = spot("engine")


def _world() -> WorldSession:
    a_world = world_in_memory(
        world=WORLD,
        spots=(_HALL, _ENGINE),
        people=(ALICE, BOB),
        vitals=(vitals(ALICE), vitals(BOB)),
        objects=(_ROSTER,),
        object_states=(ObjectState.from_declaration(_ROSTER, WorldTick(0)),),
    )
    a_world.aggregates().whereabouts().place(PersonBody(ALICE), _HALL)
    a_world.aggregates().whereabouts().place(PersonBody(BOB), _HALL)
    return a_world


def _people_at(where: str) -> PeopleSelection:
    return PeopleSelection(where=IsAtSpotCondition(who=EachPerson(), spot=spot(where), failure_text=NoText()))


class TestPeopleCount:
    """PeopleCount が、条件と同じ選び方で選んだ人の数を、読んだ時点の世界から数字の文で返すことを保証する。"""

    def test_reads_how_many_people_are_selected(self) -> None:
        """食堂に alice と bob がいて機関室に誰もいないとき、食堂の人数は「2」、機関室は「0」と読む。"""
        facts = _world().facts()

        assert PeopleCount(people=_people_at("hall")).read_in(facts, _BY_ALICE) == "2"
        assert PeopleCount(people=_people_at("engine")).read_in(facts, _BY_ALICE) == "0"

    def test_reads_the_count_again_after_someone_moves(self) -> None:
        """同じ世界で bob が機関室へ移ったあとに読み直すと、食堂は「1」、機関室は「1」になる。"""
        a_world = _world()
        facts = a_world.facts()
        hall = PeopleCount(people=_people_at("hall"))
        assert hall.read_in(facts, _BY_ALICE) == "2"

        a_world.aggregates().whereabouts().teleport(PersonBody(BOB), _ENGINE, WorldTick(1))

        assert hall.read_in(facts, _BY_ALICE) == "1"
        assert PeopleCount(people=_people_at("engine")).read_in(facts, _BY_ALICE) == "1"


class TestObjectValueReading:
    """ObjectValue が、物の状態の今の値 (数・在庫・書いた文) を文として返すことを保証する。"""

    def test_reads_a_count(self) -> None:
        """当番表の点検回数が 3 なら「3」と読む。"""
        assert ObjectValue(key=_CHECKS, when_empty=NoTextWhenEmpty()).read_in(_world().facts(), _BY_ALICE) == "3"

    def test_reads_a_stock(self) -> None:
        """燃料の在庫が 4 なら「4」と読む。"""
        assert ObjectValue(key=_FUEL, when_empty=NoTextWhenEmpty()).read_in(_world().facts(), _BY_ALICE) == "4"

    def test_reads_written_text(self) -> None:
        """当番表に「機関室は異常なし」と書かれたあとは、その文をそのまま読む。"""
        a_world = _world()
        a_world.aggregates().object_state(ObjectId("roster")).write_text(
            _NOTE, TextBody("機関室は異常なし"), ALICE, WorldTick(1)
        )
        read = ObjectValue(key=_NOTE, when_empty=TextWhenEmpty("まだ何も書かれていない"))

        assert read.read_in(a_world.facts(), _BY_ALICE) == "機関室は異常なし"

    def test_reads_the_words_for_empty_while_nothing_is_written(self) -> None:
        """当番表にまだ何も書かれていないときは、作者が when_empty に書いた「まだ何も書かれていない」を読む。"""
        read = ObjectValue(key=_NOTE, when_empty=TextWhenEmpty("まだ何も書かれていない"))

        assert read.read_in(_world().facts(), _BY_ALICE) == "まだ何も書かれていない"


class TestObjectValueDeclaration:
    """ObjectValue が、読める鍵の種類と when_empty の有無を宣言の時点で確かめることを保証する。"""

    def test_written_text_without_words_for_empty_is_refused(self) -> None:
        """空になりうる書いた文の鍵を when_empty なしで読もうとすると TextWhenEmptyMissingException を投げる。"""
        with pytest.raises(TextWhenEmptyMissingException):
            ObjectValue(key=_NOTE, when_empty=NoTextWhenEmpty())

    @pytest.mark.parametrize("key", [pytest.param(_CHECKS, id="count"), pytest.param(_FUEL, id="stock")])
    def test_words_for_empty_on_a_key_that_always_has_a_value_are_refused(self, key: ObjectStateKeyDeclaration) -> None:
        """必ず値がある数・在庫の鍵に when_empty を書くと、出ることのない文なので TextWhenEmptyNeverShownException を投げる。"""
        with pytest.raises(TextWhenEmptyNeverShownException):
            ObjectValue(key=key, when_empty=TextWhenEmpty("無い"))

    @pytest.mark.parametrize("key", [pytest.param(_SIGNED, id="flag"), pytest.param(_SHIFT, id="choice")])
    def test_key_whose_value_has_no_words_is_refused(self, key: ObjectStateKeyDeclaration) -> None:
        """旗と選択肢の値には文にする言葉が無いので、読もうとすると ObjectValueWithoutWordsException を投げる。"""
        with pytest.raises(ObjectValueWithoutWordsException):
            ObjectValue(key=key, when_empty=NoTextWhenEmpty())

    @pytest.mark.parametrize("text", ["", "   "])
    def test_blank_words_for_empty_are_refused(self, text: str) -> None:
        """when_empty に空白だけの文を書くと、壊れた文が出るので TextWhenEmptyBlankException を投げる。"""
        with pytest.raises(TextWhenEmptyBlankException):
            TextWhenEmpty(text)


def _roll_call(where: str, written_as: str = "{names}がいる。") -> PeopleNames:
    return PeopleNames(
        people=_people_at(where),
        written_as=TextWithUnassignedPeople(written_as),
        when_empty=TextWhenEmpty("誰もいない。"),
        separator="・",
    )


class TestPeopleNames:
    """PeopleNames が、選んだ人の名前を id の順に並べた文を作り、誰も選ばれなければ when_empty の文にすることを保証する。"""

    def test_names_are_joined_in_the_order_of_ids(self) -> None:
        """食堂に alice と bob がいると、alice、bob の順に「・」でつないだ「{…}・{…}がいる。」になる。"""
        written = _roll_call("hall").written_at("here", _world().facts(), _BY_ALICE)

        assert written == TextWithUnassignedPeople("{here_1}・{here_2}がいる。").about({"here_1": ALICE, "here_2": BOB})

    def test_no_one_selected_gives_the_text_when_empty(self) -> None:
        """機関室に誰もいないと、名前の無い「誰もいない。」になる。"""
        written = _roll_call("engine").written_at("here", _world().facts(), _BY_ALICE)

        assert written == TextWithUnassignedPeople("誰もいない。").about({})

    @pytest.mark.parametrize(
        "written_as", ["誰かがいる。", "{names}と{actor}がいる。"], ids=["no_names", "someone_else"]
    )
    def test_written_as_must_write_only_the_names(self, written_as: str) -> None:
        """written_as が {names} を書かないか、ほかの人も書くと PeopleNamesPlaceholderException を投げる。書き忘れた名前が黙って消えないため。"""
        with pytest.raises(PeopleNamesPlaceholderException):
            _roll_call("hall", written_as)
