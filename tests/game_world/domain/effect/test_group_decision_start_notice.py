from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.effect.group_decision_start_notice import (
    Gathering,
    GroupDecisionStartNotice,
    NoAnnouncementWithoutCaller,
)
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds

_MORI, _SENA = PersonId("mori"), PersonId("sena")
_EVERYONE = frozenset({_MORI, _SENA})
_CALLED = TextWithUnassignedPeople("{called_by}が緊急招集をかけた。")
_BUZZER = TextWithUnassignedPeople("緊急招集のブザーが鳴った。")


def _named(notice: GroupDecisionStartNotice, called_by: PersonId | NoActingPerson) -> str:
    [told] = notice.announced(called_by, frozenset(), "・", _EVERYONE, WorldTick(3))
    return told.text.template.template.format(**{key: person.value for key, person in told.text.people.items()})


class TestGroupDecisionStartNotice:
    """GroupDecisionStartNotice が、始めた人がいれば名前つきの文を、いなければ名前なしの文を選び、名前なしで始められない文を読み込みで断れるようにすることを保証する。"""

    def test_started_by_someone_names_the_caller(self) -> None:
        """mori が始めると「moriが緊急招集をかけた。」が渡した全員に届く。"""
        notice = GroupDecisionStartNotice(_CALLED, _BUZZER)

        [told] = notice.announced(_MORI, frozenset(), "・", _EVERYONE, WorldTick(3))
        assert (_named(notice, _MORI), told.audience, told.kind) == (
            "moriが緊急招集をかけた。",
            _EVERYONE,
            StimulusKindInDeliveryOrder.GROUP_DECISION_STARTED,
        )

    def test_started_by_a_happening_uses_the_text_without_caller(self) -> None:
        """始めた人がいない (出来事から始めた) ときは「緊急招集のブザーが鳴った。」になる。"""
        assert _named(GroupDecisionStartNotice(_CALLED, _BUZZER), NoActingPerson()) == "緊急招集のブザーが鳴った。"

    def test_only_a_named_text_requires_someone_who_acts(self) -> None:
        """名前なしの文が無く {called_by} を書いた文だけなら、行った人を要るものに入れ、出来事に置くと読み込みで断られる。名前なしの文があれば何も要らない。"""
        named_only = GroupDecisionStartNotice(_CALLED, NoAnnouncementWithoutCaller())

        assert (named_only.requirements(), GroupDecisionStartNotice(_CALLED, _BUZZER).requirements()) == (
            replace(Requirements.nothing(), subjects=frozenset({SubjectKind.ACTOR})),
            Requirements.nothing(),
        )

    def test_text_without_names_serves_both_ways(self) -> None:
        """{called_by} を書かない文だけなら、行った人がいてもいなくても同じ文で知らせ、何も要らない。"""
        notice = GroupDecisionStartNotice(_BUZZER, NoAnnouncementWithoutCaller())

        assert (_named(notice, _MORI), _named(notice, NoActingPerson()), notice.requirements()) == (
            "緊急招集のブザーが鳴った。",
            "緊急招集のブザーが鳴った。",
            Requirements.nothing(),
        )

    def test_naming_someone_in_the_text_without_caller_is_refused(self) -> None:
        """名前なしの文に {called_by} を書くと GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            GroupDecisionStartNotice(_CALLED, _CALLED)


_HAGI, _AOI = PersonId("hagi"), PersonId("aoi")
_GATHERING = Gathering(
    missing=PeopleSelection(where=AlwaysHolds()),
    some_missing=TextWithUnassignedPeople("集会室に集まったが、{missing}の姿は無かった。"),
    none_missing=TextWithUnassignedPeople("集会室に全員が集まった。"),
    only_listener_missing=TextWithUnassignedPeople("集会室に人が集まった。"),
)
_CALLED_TO_GATHER = TextWithUnassignedPeople("{called_by}が緊急招集をかけた。{gathering}")
_FOUR = frozenset({_MORI, _SENA, _HAGI, _AOI})


def _heard_by(
    notice: GroupDecisionStartNotice, called_by: PersonId | NoActingPerson, missing: frozenset[PersonId]
) -> dict[str, str]:
    heard: dict[str, str] = {}
    for told in notice.announced(called_by, missing, "・", _FOUR, WorldTick(3)):
        text = told.text.template.template.format(**{key: person.value for key, person in told.text.people.items()})
        for listener in told.audience:
            assert listener.value not in heard
            heard[listener.value] = text
    return heard


class TestGatheringNamesWhoIsMissing:
    """GroupDecisionStartNotice の gathering が、集まったときにいない人の名前だけを id の順に並べ、聞く本人の名前は本人に聞かせず、書き方の誤りを読み込みで断ることを保証する (#2569)。"""

    def test_missing_people_are_named_in_order_to_the_others(self) -> None:
        """mori・hagi がいないと、sena と aoi には id の順に「・」でつないだ「senaが緊急招集をかけた。集会室に集まったが、hagi・moriの姿は無かった。」が届く。"""
        notice = GroupDecisionStartNotice(_CALLED_TO_GATHER, NoAnnouncementWithoutCaller(), _GATHERING)

        heard = _heard_by(notice, _SENA, frozenset({_MORI, _HAGI}))

        assert (heard["sena"], heard["aoi"]) == (
            "senaが緊急招集をかけた。集会室に集まったが、hagi・moriの姿は無かった。",
            "senaが緊急招集をかけた。集会室に集まったが、hagi・moriの姿は無かった。",
        )

    def test_the_missing_do_not_hear_their_own_name(self) -> None:
        """mori・hagi がいないと、mori には「…hagiの姿は無かった。」、hagi には「…moriの姿は無かった。」と、本人の名前を外した文が 1 つだけ届く。"""
        notice = GroupDecisionStartNotice(_CALLED_TO_GATHER, NoAnnouncementWithoutCaller(), _GATHERING)

        heard = _heard_by(notice, _SENA, frozenset({_MORI, _HAGI}))

        assert (heard["mori"], heard["hagi"]) == (
            "senaが緊急招集をかけた。集会室に集まったが、hagiの姿は無かった。",
            "senaが緊急招集をかけた。集会室に集まったが、moriの姿は無かった。",
        )

    def test_the_only_one_missing_hears_that_people_gathered(self) -> None:
        """mori だけがいないと、mori には全員とも誰かがいないとも言わない「senaが緊急招集をかけた。集会室に人が集まった。」が届き、ほかの人には mori の名前が並ぶ。"""
        notice = GroupDecisionStartNotice(_CALLED_TO_GATHER, NoAnnouncementWithoutCaller(), _GATHERING)

        heard = _heard_by(notice, _SENA, frozenset({_MORI}))

        assert (heard["mori"], heard["aoi"]) == (
            "senaが緊急招集をかけた。集会室に人が集まった。",
            "senaが緊急招集をかけた。集会室に集まったが、moriの姿は無かった。",
        )

    def test_no_one_missing_says_everyone_gathered(self) -> None:
        """いない人が無ければ、4 人全員に「senaが緊急招集をかけた。集会室に全員が集まった。」が届く。"""
        notice = GroupDecisionStartNotice(_CALLED_TO_GATHER, NoAnnouncementWithoutCaller(), _GATHERING)

        assert _heard_by(notice, _SENA, frozenset()) == dict.fromkeys(
            ("mori", "sena", "hagi", "aoi"), "senaが緊急招集をかけた。集会室に全員が集まった。"
        )

    def test_text_without_caller_can_name_who_is_missing(self) -> None:
        """名前なしの文にも {gathering} を書け、始めた人がいなくても sena に「ブザーが鳴った。集会室に集まったが、moriの姿は無かった。」と知らせる。"""
        notice = GroupDecisionStartNotice(
            _CALLED_TO_GATHER, TextWithUnassignedPeople("ブザーが鳴った。{gathering}"), _GATHERING
        )

        assert (
            _heard_by(notice, NoActingPerson(), frozenset({_MORI}))["sena"]
            == "ブザーが鳴った。集会室に集まったが、moriの姿は無かった。"
        )

    def test_declared_gathering_must_be_written_in_the_text(self) -> None:
        """gathering を書いたのに知らせの文が {gathering} を書かなければ、名前が黙って届かないので GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            GroupDecisionStartNotice(_CALLED, NoAnnouncementWithoutCaller(), _GATHERING)

    def test_gathering_cannot_be_written_without_declaring_it(self) -> None:
        """gathering を書かずに文が {gathering} を書くと GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            GroupDecisionStartNotice(_CALLED_TO_GATHER, NoAnnouncementWithoutCaller())

    @pytest.mark.parametrize(
        ("some_missing", "none_missing", "only_listener_missing"),
        [
            ("集会室に集まった。", "全員が集まった。", "人が集まった。"),
            ("{missing}と{called_by}がいない。", "全員が集まった。", "人が集まった。"),
            ("{missing}の姿は無かった。", "{missing}がいる。", "人が集まった。"),
            ("{missing}の姿は無かった。", "全員が集まった。", "{missing}が集まった。"),
        ],
    )
    def test_texts_that_misname_who_is_missing_are_refused(
        self, some_missing: str, none_missing: str, only_listener_missing: str
    ) -> None:
        """いない人の文が {missing} だけを書いていないか、全員が集まった文・本人だけがいない文が人を書くと GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            Gathering(
                missing=PeopleSelection(where=AlwaysHolds()),
                some_missing=TextWithUnassignedPeople(some_missing),
                none_missing=TextWithUnassignedPeople(none_missing),
                only_listener_missing=TextWithUnassignedPeople(only_listener_missing),
            )
