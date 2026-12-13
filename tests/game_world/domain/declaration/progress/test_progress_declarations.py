from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.progress import (
    FlagDeclaration,
    GroupDecisionDeclaration,
    OutcomeDeclaration,
)
from ai_rpg_world.game_world.domain.exception.world_progress_exception import (
    UnknownPersonInOutcomeAnnouncementException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    FlagId,
    GroupDecisionId,
    OutcomeId,
    PersonId,
    WorldTick,
)


class TestFlagDeclarationAsKey:
    """FlagDeclaration が、条件の見る旗の集合 (waits_for_flags など) に入れられることを保証する。"""

    def test_declarations_with_same_fields_are_equal_and_hash_alike(self) -> None:
        """同じ欄を持つ 2 つの FlagDeclaration は等しく、集合では 1 つにまとまる。"""
        first = FlagDeclaration(flag_id=FlagId("power_on"), initially_raised=False)
        second = FlagDeclaration(flag_id=FlagId("power_on"), initially_raised=False)

        assert first == second
        assert len({first, second}) == 1


class TestGroupDecisionDeclarationAsKey:
    """GroupDecisionDeclaration が、集団の決定の記録のキーとして使えることを保証する。"""

    def test_declarations_with_same_fields_are_equal_and_hash_alike(self) -> None:
        """同じ欄を持つ 2 つの GroupDecisionDeclaration は等しく、集合では 1 つにまとまる。"""
        first = GroupDecisionDeclaration(
            decision_id=GroupDecisionId("exile_vote"),
            name=DisplayName("追放の投票"),
            abstain_allowed=True,
            reveals_ballots=False,
        )
        second = GroupDecisionDeclaration(
            decision_id=GroupDecisionId("exile_vote"),
            name=DisplayName("追放の投票"),
            abstain_allowed=True,
            reveals_ballots=False,
        )

        assert first == second
        assert len({first, second}) == 1


class TestOutcomeAnnouncement:
    """OutcomeDeclaration.announcement が、結末を迎えた人を割り当てる前の文として持たれることを保証する。"""

    def test_keeps_person_placeholders_unassigned(self) -> None:
        """announcement の人のプレースホルダーは、宣言の時点では割り当てられずに残る。"""
        outcome = OutcomeDeclaration(
            outcome_id=OutcomeId("rescued"),
            announcement=TextWithUnassignedPeople("{each_person}は昇降機で外へ出た。"),
        )

        assert outcome.announcement.placeholders() == frozenset({"each_person"})


class TestOutcomeAnnouncementTo:
    """OutcomeDeclaration.announcement_to が、結末の文に {each_person} があれば結末を迎えた人を入れ、無ければ文をそのまま届けることを保証する。"""

    def test_text_naming_each_person_names_the_person_who_reached_it(self) -> None:
        """「{each_person}は昇降機で外へ出た。」の結末をハルに知らせると、{each_person} にハルを当てた文になる。"""
        outcome = OutcomeDeclaration(
            outcome_id=OutcomeId("rescued"),
            announcement=TextWithUnassignedPeople("{each_person}は昇降機で外へ出た。"),
        )

        stimulus = outcome.announcement_to(PersonId("haru"), WorldTick(3))

        assert stimulus.text == outcome.announcement.about({"each_person": PersonId("haru")})

    def test_text_without_placeholders_is_delivered_as_written(self) -> None:
        """人の穴の無い「点検の期限が過ぎた。」の結末をハルに知らせても落ちず、誰も当てない文がそのままハルに届く。"""
        outcome = OutcomeDeclaration(
            outcome_id=OutcomeId("checks_not_stopped"),
            announcement=TextWithUnassignedPeople("点検の期限が過ぎた。"),
        )

        stimulus = outcome.announcement_to(PersonId("haru"), WorldTick(3))

        assert stimulus.text == TextWithUnassignedPeople("点検の期限が過ぎた。").about({})
        assert stimulus.audience == frozenset({PersonId("haru")})


class TestOutcomeAnnouncementNames:
    """OutcomeDeclaration が、結末の文に {each_person} 以外の人の穴を書くと作る時点で断ることを保証する。"""

    @pytest.mark.parametrize("template", ["{person}は外へ出た。", "{each_person}と{actor}は外へ出た。"])
    def test_unknown_placeholder_is_refused_with_how_to_fix_it(self, template: str) -> None:
        """結末の文に {person} や {actor} のような {each_person} 以外の穴を書くと UnknownPersonInOutcomeAnnouncementException を投げ、理由に {each_person} を書くか穴を消す直し方が出る。"""
        with pytest.raises(UnknownPersonInOutcomeAnnouncementException) as raised:
            OutcomeDeclaration(outcome_id=OutcomeId("rescued"), announcement=TextWithUnassignedPeople(template))

        assert "{each_person}" in str(raised.value)
        assert "remove" in str(raised.value)
