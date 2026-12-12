from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.effect.group_decision_start_notice import (
    GroupDecisionStartNotice,
    NoAnnouncementWithoutCaller,
)
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick

_MORI, _SENA = PersonId("mori"), PersonId("sena")
_EVERYONE = frozenset({_MORI, _SENA})
_CALLED = TextWithUnassignedPeople("{called_by}が緊急招集をかけた。")
_BUZZER = TextWithUnassignedPeople("緊急招集のブザーが鳴った。")


def _named(notice: GroupDecisionStartNotice, called_by: PersonId | NoActingPerson) -> str:
    told = notice.announced(called_by, _EVERYONE, WorldTick(3))
    return told.text.template.template.format(**{key: person.value for key, person in told.text.people.items()})


class TestGroupDecisionStartNotice:
    """GroupDecisionStartNotice が、始めた人がいれば名前つきの文を、いなければ名前なしの文を選び、名前なしで始められない文を読み込みで断れるようにすることを保証する。"""

    def test_started_by_someone_names_the_caller(self) -> None:
        """mori が始めると「moriが緊急招集をかけた。」が渡した全員に届く。"""
        notice = GroupDecisionStartNotice(_CALLED, _BUZZER)

        assert (_named(notice, _MORI), notice.announced(_MORI, _EVERYONE, WorldTick(3)).audience) == (
            "moriが緊急招集をかけた。",
            _EVERYONE,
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
