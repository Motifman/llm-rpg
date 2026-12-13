from __future__ import annotations

import pytest

from ai_rpg_world.being.contract import PersonInText, TextWithPeople, UnidentifiedPerson
from ai_rpg_world.game_world.domain.exception.people_exception import (
    MalformedTemplateException,
    PlaceholderNamesTwoPeopleException,
    PlaceholdersAndPeopleMismatchException,
)
from ai_rpg_world.game_world.domain.people import (
    NoVisibleName,
    PersonHandle,
    PersonRef,
    TextWithAssignedPeople,
    Unidentified,
)
from ai_rpg_world.game_world.domain.value_object import DescriptionText, DisplayName


def _ref(handle: int) -> PersonRef:
    return PersonRef(handle=PersonHandle(handle), appearance=DescriptionText("旅装の女"), visible_name=NoVisibleName())


class TestTextWithAssignedPeoplePlaceholders:
    """TextWithAssignedPeople の文の人のプレースホルダーと、people の鍵が過不足なく揃っていることを保証する。"""

    def test_text_without_placeholders_needs_no_people(self) -> None:
        """プレースホルダーの無い文は、people を空にして作れる。"""
        text = TextWithAssignedPeople(template="扉が軋んだ。", people={})

        assert text.people == {}

    def test_each_placeholder_is_paired_with_a_person(self) -> None:
        """{actor} と {target} のプレースホルダーに、それぞれ PersonRef と Unidentified を渡して作れる。"""
        text = TextWithAssignedPeople(
            template="{actor}が{target}に薬を渡した。",
            people={"actor": _ref(1), "target": Unidentified()},
        )

        assert text.people == {"actor": _ref(1), "target": Unidentified()}

    def test_placeholder_used_twice_needs_one_person(self) -> None:
        """同じプレースホルダーを 2 度使う文は、そのプレースホルダーの人を 1 人だけ持てばよい。"""
        text = TextWithAssignedPeople(template="{actor}は{actor}の荷を下ろした。", people={"actor": _ref(1)})

        assert text.people == {"actor": _ref(1)}

    def test_placeholder_without_person_raises_domain_exception(self) -> None:
        """プレースホルダーがあるのに people にその人が無いと PlaceholdersAndPeopleMismatchException を投げる。Being に埋まらないプレースホルダーが渡らないため。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextWithAssignedPeople(template="{actor}が{target}を起こした。", people={"actor": _ref(1)})

    def test_person_without_placeholder_raises_domain_exception(self) -> None:
        """people に文に無いプレースホルダーの人があると PlaceholdersAndPeopleMismatchException を投げる。書き間違えたプレースホルダーの名前を見逃さないため。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextWithAssignedPeople(template="扉が軋んだ。", people={"actor": _ref(1)})

    def test_escaped_braces_are_text_not_placeholders(self) -> None:
        """{{ と }} は文字の括弧として扱い、プレースホルダーにしない。"""
        text = TextWithAssignedPeople(template="壁に{{印}}が刻まれている。", people={})

        assert text.template == "壁に{{印}}が刻まれている。"

    def test_people_given_later_change_does_not_reach_the_text(self) -> None:
        """作ったあとに渡した dict を書き換えても、TextWithAssignedPeople の人は変わらない。"""
        people = {"actor": _ref(1)}
        text = TextWithAssignedPeople(template="{actor}が座った。", people=people)

        people["actor"] = _ref(2)

        assert text.people == {"actor": _ref(1)}

    def test_equal_template_and_people_are_equal(self) -> None:
        """文と人が同じ TextWithAssignedPeople どうしは等しい。"""
        assert TextWithAssignedPeople(
            template="{actor}が座った。", people={"actor": _ref(1)}
        ) == TextWithAssignedPeople(template="{actor}が座った。", people={"actor": _ref(1)})


class TestTextWithAssignedPeopleMalformedTemplate:
    """TextWithAssignedPeople のプレースホルダーが、名前の付いた人のプレースホルダーの書き方だけを受け付けることを保証する。"""

    @pytest.mark.parametrize(
        "template",
        [
            "{}が座った。",
            "{0}が座った。",
            "{actor!r}が座った。",
            "{actor:>3}が座った。",
            "{actor:}が座った。",
            "{actor:{target}}が座った。",
            "{actor.name}が座った。",
            "{actor[0]}が座った。",
            "{actor が座った。",
            "actor} が座った。",
        ],
    )
    def test_placeholder_not_named_after_a_person_raises_domain_exception(self, template: str) -> None:
        """位置のプレースホルダー、変換、書式指定、属性や添字、閉じていない括弧を含む文は MalformedTemplateException を投げる。プレースホルダーは人だけで、人の中身を文が読みに行かないため。"""
        with pytest.raises(MalformedTemplateException):
            TextWithAssignedPeople(template=template, people={"actor": _ref(1)})


class TestTextWithAssignedPeopleForBeing:
    """TextWithAssignedPeople.for_being が、Being の契約の文の形に変えることを保証する。"""

    def test_text_without_people_becomes_plain_letters(self) -> None:
        """人のいない文は文字になり、{{ }} は括弧の文字に戻る。"""
        text = TextWithAssignedPeople(template="{{札}}が掛かっている。", people={})

        assert text.for_being() == "{札}が掛かっている。"

    def test_text_with_people_keeps_the_placeholders_and_their_people(self) -> None:
        """人のいる文は、穴を残したまま人の印を付けて渡る。名前の見えない人は名前を持たず、見分けられない人は印を持たない。"""
        text = TextWithAssignedPeople(
            template="{actor}が{target}を見た。", people={"actor": _ref(2), "target": Unidentified()}
        )

        assert text.for_being() == TextWithPeople(
            template="{actor}が{target}を見た。",
            people={
                "actor": PersonInText(handle=2, appearance="旅装の女", visible_name=None),
                "target": UnidentifiedPerson(),
            },
        )

    def test_visible_name_goes_with_the_person(self) -> None:
        """名前の見えている人は、見えている名前を持って渡る。"""
        named = PersonRef(
            handle=PersonHandle(1), appearance=DescriptionText("旅装の女"), visible_name=DisplayName("ミオ")
        )

        assert named.for_being() == PersonInText(handle=1, appearance="旅装の女", visible_name="ミオ")


class TestTextWithAssignedPeopleFollowedBy:
    """TextWithAssignedPeople.followed_by が、2 つの文をつなぎ、同じ置き場所が別の人を指すときはつながないことを保証する。"""

    def test_texts_and_people_are_joined(self) -> None:
        """「{a}に声をかけた。」に「{b}が振り向いた。」を続けると、文がつながり、a と b の両方の人を持つ。"""
        joined = TextWithAssignedPeople(template="{a}に声をかけた。", people={"a": _ref(1)}).followed_by(
            TextWithAssignedPeople(template="{b}が振り向いた。", people={"b": _ref(2)})
        )

        assert joined == TextWithAssignedPeople(
            template="{a}に声をかけた。{b}が振り向いた。", people={"a": _ref(1), "b": _ref(2)}
        )

    def test_same_placeholder_for_two_people_is_refused(self) -> None:
        """前の文の {a} が 1 番の人、後の文の {a} が 2 番の人を指すと、PlaceholderNamesTwoPeopleException を投げる。"""
        first = TextWithAssignedPeople(template="{a}が来た。", people={"a": _ref(1)})

        with pytest.raises(PlaceholderNamesTwoPeopleException):
            first.followed_by(TextWithAssignedPeople(template="{a}が去った。", people={"a": _ref(2)}))
