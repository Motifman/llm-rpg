from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.person_conditions import IsAtSpotCondition
from ai_rpg_world.game_world.domain.condition.subject import Actor, EachPerson, SubjectKind
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues
from ai_rpg_world.game_world.domain.condition.world_value_reads import (
    ObjectValue,
    PeopleCount,
    PeopleNames,
    TextWhenEmpty,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    NothingWritten,
    ObjectAppearance,
    ObjectDeclaration,
    ObjectStateKeyDeclaration,
    TextBody,
    WrittenTextStateKind,
)
from ai_rpg_world.game_world.domain.exception.condition_exception import (
    UnknownPersonPlaceholderException,
    UnusedWorldValueReadException,
    WorldValueReadNamedAsPersonException,
)
from ai_rpg_world.game_world.domain.objects_and_items import ObjectState
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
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
_HALL = spot("hall")
_ENGINE = spot("engine")


def _count_at(where: str) -> PeopleCount:
    return PeopleCount(
        people=PeopleSelection(where=IsAtSpotCondition(who=EachPerson(), spot=spot(where), failure_text=NoText()))
    )


def _names_at(where: str) -> PeopleNames:
    return PeopleNames(
        people=_count_at(where).people,
        written_as=TextWithUnassignedPeople("{names}がいる。"),
        when_empty=TextWhenEmpty("誰もいない。"),
        separator="・",
    )


def _board() -> TextWithWorldValues:
    return TextWithWorldValues(
        text=TextWithUnassignedPeople("{actor}が見ると、食堂に {hall} 人、機関室に {engine} 人と出ている。"),
        reads={"hall": _count_at("hall"), "engine": _count_at("engine")},
    )


class TestReadingIntoText:
    """TextWithWorldValues.read_in が、読み方で読んだ値を穴に入れ、人の穴にきっかけの人を当てることを保証する。"""

    def test_values_fill_their_holes_and_person_holes_take_the_trigger_person(self) -> None:
        """食堂に 2 人、機関室に 0 人なら、数が入り、{actor} には行った alice が当たる。"""
        a_world = world_in_memory(
            world=WORLD, spots=(_HALL, _ENGINE), people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB))
        )
        a_world.aggregates().whereabouts().place(PersonBody(ALICE), _HALL)
        a_world.aggregates().whereabouts().place(PersonBody(BOB), _HALL)

        read = _board().read_in(a_world.facts(), _BY_ALICE)

        assert read == TextWithUnassignedPeople("{actor}が見ると、食堂に 2 人、機関室に 0 人と出ている。").about(
            {"actor": ALICE}
        )

    def test_braces_in_a_read_value_stay_letters(self) -> None:
        """札に「{target}」と書かれていても、差し込んだ文では人の穴にならず文字として残る。"""
        note = ObjectStateKeyDeclaration(
            object_id=ObjectId("sign"), key=StateKeyId("note"), kind=WrittenTextStateKind(), initial=NothingWritten()
        )
        sign = ObjectDeclaration(
            object_id=ObjectId("sign"),
            spot_id=SpotId("hall"),
            name=DisplayName("札"),
            description=DescriptionText("札がある"),
            appearance=ObjectAppearance(seen_in_dark=False, hidden_until_revealed=False),
            state_keys=(note,),
        )
        a_world = world_in_memory(
            world=WORLD,
            spots=(_HALL,),
            people=(ALICE,),
            vitals=(vitals(ALICE),),
            objects=(sign,),
            object_states=(ObjectState.from_declaration(sign, WorldTick(0)),),
        )
        a_world.aggregates().object_state(ObjectId("sign")).write_text(note, TextBody("{target}"), ALICE, WorldTick(1))
        text = TextWithWorldValues(
            text=TextWithUnassignedPeople("札には {note} とある。"),
            reads={"note": ObjectValue(key=note, when_empty=TextWhenEmpty("何も無い"))},
        )

        read = text.read_in(a_world.facts(), _BY_ALICE)

        assert read == TextWithUnassignedPeople("札には {{target}} とある。").about({})

    def test_text_without_reads_is_unchanged(self) -> None:
        """reads の無い文は、読んでもそのままの文で、行った alice が {actor} に当たる。"""
        plain = TextWithWorldValues.plain(TextWithUnassignedPeople("{actor}は札を見た。"))
        a_world = world_in_memory(world=WORLD, people=(ALICE,), vitals=(vitals(ALICE),))

        assert plain.read_in(a_world.facts(), _BY_ALICE) == TextWithUnassignedPeople("{actor}は札を見た。").about(
            {"actor": ALICE}
        )

    def test_people_named_by_two_reads_do_not_mix(self) -> None:
        """食堂に alice、機関室に bob がいるとき、行った人の穴と名前を並べる読み方 2 つを 1 つの文に書くと、それぞれの穴にその読み方の人だけが当たる。"""
        a_world = world_in_memory(
            world=WORLD, spots=(_HALL, _ENGINE), people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB))
        )
        a_world.aggregates().whereabouts().place(PersonBody(ALICE), _HALL)
        a_world.aggregates().whereabouts().place(PersonBody(BOB), _ENGINE)
        text = TextWithWorldValues(
            text=TextWithUnassignedPeople("{actor}の点呼。{here}{here_1}"),
            reads={"here": _names_at("hall"), "here_1": _names_at("engine")},
        )

        read = text.read_in(a_world.facts(), _BY_ALICE)

        assert read == TextWithUnassignedPeople("{actor}の点呼。{here_1}がいる。{here_1_1}がいる。").about(
            {"actor": ALICE, "here_1": ALICE, "here_1_1": BOB}
        )


class TestDeclaringReads:
    """TextWithWorldValues が、穴と読み方の食い違いを宣言の時点、または要件の点検で止めることを保証する。"""

    def test_read_without_a_hole_is_refused(self) -> None:
        """文に {kitchen} の穴が無いのに kitchen の読み方を書くと UnusedWorldValueReadException を投げる。"""
        with pytest.raises(UnusedWorldValueReadException):
            TextWithWorldValues(
                text=TextWithUnassignedPeople("食堂に {hall} 人。"),
                reads={"hall": _count_at("hall"), "kitchen": _count_at("engine")},
            )

    def test_read_named_like_a_person_is_refused(self) -> None:
        """読み方に actor のような人を表す名前を付けると WorldValueReadNamedAsPersonException を投げる。"""
        with pytest.raises(WorldValueReadNamedAsPersonException):
            TextWithWorldValues(text=TextWithUnassignedPeople("{actor} 人。"), reads={"actor": _count_at("hall")})

    def test_hole_neither_read_nor_person_is_refused(self) -> None:
        """読み方にも人にも無い穴 {kitchen} を書くと UnknownPersonPlaceholderException を投げる。"""
        with pytest.raises(UnknownPersonPlaceholderException):
            TextWithWorldValues(
                text=TextWithUnassignedPeople("食堂に {hall} 人、台所に {kitchen} 人。"),
                reads={"hall": _count_at("hall")},
            )

    def test_requirements_combine_person_holes_and_reads(self) -> None:
        """人の穴が無くても、本人の居場所で数える読み方があれば、要件は本人を求める。値の穴 {here} は人として数えない。"""
        here = PeopleCount(
            people=PeopleSelection(where=IsAtSpotCondition(who=Actor(), spot=_HALL, failure_text=NoText()))
        )
        text = TextWithWorldValues(text=TextWithUnassignedPeople("周りに {here} 人。"), reads={"here": here})

        assert text.requirements().subjects == frozenset({SubjectKind.ACTOR})
