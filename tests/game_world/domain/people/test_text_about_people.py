from __future__ import annotations

from collections.abc import Mapping

import pytest

from ai_rpg_world.game_world.domain.exception.people_exception import (
    PlaceholderNamesTwoPeopleException,
    PlaceholdersAndPeopleMismatchException,
)
from ai_rpg_world.game_world.domain.people import (
    NoVisibleName,
    PeopleAsSeen,
    PersonHandle,
    PersonRef,
    TextAboutPeople,
    TextWithAssignedPeople,
    TextWithUnassignedPeople,
    Unidentified,
)
from ai_rpg_world.game_world.domain.value_object import PersonId

_ALICE = PersonId("alice")
_BOB = PersonId("bob")
_WOKE_UP = TextWithUnassignedPeople("{actor}が{target}を起こした。")


def _ref(handle: int, appearance: str) -> PersonRef:
    return PersonRef(handle=PersonHandle(handle), appearance=appearance, visible_name=NoVisibleName())


class _ViewFromOnePerson(PeopleAsSeen):
    def __init__(self, refs: Mapping[PersonId, PersonRef]) -> None:
        self._refs = refs

    def ref_of(self, person: PersonId) -> PersonRef:
        return self._refs[person]

    def in_text(self, person: PersonId) -> PersonRef:
        return self._refs[person]

    def knowing(self, person: PersonId) -> _ViewFromOnePerson:
        return self


class TestAbout:
    """TextWithUnassignedPeople.about が、プレースホルダーに誰のことかだけを当てた文を作ることを保証する。"""

    def test_about_pairs_each_placeholder_with_a_person_id(self) -> None:
        """「{actor}が{target}を起こした。」に actor=alice、target=bob を当てると、同じ文と人を持つ TextAboutPeople になる。"""
        about = _WOKE_UP.about({"actor": _ALICE, "target": _BOB})

        assert about == TextAboutPeople(template=_WOKE_UP, people={"actor": _ALICE, "target": _BOB})

    def test_about_missing_a_person_raises_domain_exception(self) -> None:
        """プレースホルダーの人が欠けた people で about すると PlaceholdersAndPeopleMismatchException を投げる。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            _WOKE_UP.about({"actor": _ALICE})


class TestTextAboutPeople:
    """TextAboutPeople が、プレースホルダーと人の鍵の揃いを作るときに確かめ、見る人ごとの呼び方を当てた文にすることを保証する。"""

    def test_explains_is_true(self) -> None:
        """人を当てはめた文は失敗を説明する文があるので、explains は True を返す。"""
        assert _WOKE_UP.about({"actor": _ALICE, "target": _BOB}).explains() is True

    def test_extra_person_is_refused_when_made(self) -> None:
        """文に無いプレースホルダーの人を含む people で作ると PlaceholdersAndPeopleMismatchException を投げる。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextAboutPeople(
                template=TextWithUnassignedPeople("{actor}が座った。"), people={"actor": _ALICE, "target": _BOB}
            )

    def test_missing_person_is_refused_when_made(self) -> None:
        """プレースホルダーの人が欠けた people で作ると PlaceholdersAndPeopleMismatchException を投げる。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextAboutPeople(template=_WOKE_UP, people={"actor": _ALICE})

    def test_seen_by_assigns_the_viewer_s_refs(self) -> None:
        """alice が bob を起こした文を、alice を「旅装の女」、bob を「髭の男」と見る人に見せると、その呼び方を当てた文になる。"""
        about = _WOKE_UP.about({"actor": _ALICE, "target": _BOB})
        traveller = _ref(1, "旅装の女")
        bearded = _ref(2, "髭の男")
        view = _ViewFromOnePerson({_ALICE: traveller, _BOB: bearded})

        assert about.seen_by(view) == TextWithAssignedPeople(
            template="{actor}が{target}を起こした。", people={"actor": traveller, "target": bearded}
        )

    def test_same_text_is_seen_differently_by_different_viewers(self) -> None:
        """同じ文を、alice の呼び方が違う 2 人に見せると、それぞれの呼び方の文になる。"""
        about = TextWithUnassignedPeople("{actor}が座った。").about({"actor": _ALICE})
        first_view = _ViewFromOnePerson({_ALICE: _ref(1, "旅装の女")})
        second_view = _ViewFromOnePerson({_ALICE: _ref(7, "外套の人")})

        assert about.seen_by(first_view).people["actor"] == _ref(1, "旅装の女")
        assert about.seen_by(second_view).people["actor"] == _ref(7, "外套の人")

    def test_unidentified_assigns_no_one_recognizable(self) -> None:
        """unidentified は、どのプレースホルダーにも見分けのつかない人 (Unidentified) を当てる。"""
        about = _WOKE_UP.about({"actor": _ALICE, "target": _BOB})

        assert about.unidentified() == TextWithAssignedPeople(
            template="{actor}が{target}を起こした。", people={"actor": Unidentified(), "target": Unidentified()}
        )


class TestFollowedBy:
    """TextAboutPeople.followed_by が、2 つの文を区切りを入れずにつなぎ、同じ穴が別の人を指すつなぎ方を断ることを保証する (#2387)。"""

    def test_texts_are_joined_without_a_separator_and_people_are_merged(self) -> None:
        """「{actor}はメモを見つけた。」(alice) のあとに「硬貨も転がっていた。」をつなぐと、1 つの文になり、{actor} は alice のまま。"""
        first = TextWithUnassignedPeople("{actor}はメモを見つけた。").about({"actor": _ALICE})
        second = TextWithUnassignedPeople("硬貨も転がっていた。").about({})

        joined = first.followed_by(second)

        assert (joined.template.template, dict(joined.people)) == (
            "{actor}はメモを見つけた。硬貨も転がっていた。",
            {"actor": _ALICE},
        )

    def test_people_of_the_following_text_are_kept(self) -> None:
        """名前の無い「硬貨が転がっていた。」のあとに「{actor}はメモを見つけた。」(alice) をつなぐと、{actor} は alice を指す。"""
        first = TextWithUnassignedPeople("硬貨が転がっていた。").about({})
        second = TextWithUnassignedPeople("{actor}はメモを見つけた。").about({"actor": _ALICE})

        joined = first.followed_by(second)

        assert (joined.template.template, dict(joined.people)) == (
            "硬貨が転がっていた。{actor}はメモを見つけた。",
            {"actor": _ALICE},
        )

    def test_same_placeholder_for_two_people_is_refused(self) -> None:
        """{actor} が alice の文に、{actor} が bob の文をつなぐと、つないだ文の {actor} が誰か決まらないので PlaceholderNamesTwoPeopleException を投げる。"""
        first = TextWithUnassignedPeople("{actor}はメモを見つけた。").about({"actor": _ALICE})
        second = TextWithUnassignedPeople("{actor}は硬貨を見つけた。").about({"actor": _BOB})

        with pytest.raises(PlaceholderNamesTwoPeopleException):
            first.followed_by(second)
