from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.salience import Notable
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.world_progress import Abstain, Ballot, VoteFor
from tests.game_world.support.verb_declarations_for_tests import everyone_votes_on
from tests.game_world.support.world_design_for_tests import group_decision, group_decision_texts

_MORI, _SENA, _KUZE = PersonId("mori"), PersonId("sena"), PersonId("kuze")
_EVERYONE = frozenset({_MORI, _SENA, _KUZE})
_NOW = WorldTick(7)
_BALLOTS = frozenset({Ballot(_MORI, VoteFor(_KUZE)), Ballot(_SENA, VoteFor(_KUZE)), Ballot(_KUZE, Abstain())})


def _named(text: object) -> str:
    template = text.template.template  # type: ignore[attr-defined]
    people = text.people  # type: ignore[attr-defined]
    return template.format(**{key: person.value for key, person in people.items()})


class TestGroupDecisionResultAnnouncement:
    """GroupDecisionRulesDeclaration が、決着と不成立の知らせを集計と一緒に組み、誰が誰に入れたかを reveals_ballots で足し分けることを保証する。"""

    def test_decided_names_the_chosen_after_the_tally_to_everyone_given(self) -> None:
        """mori と sena が kuze に入れ kuze が棄権して kuze に決まると、渡した 3 人に「投票が終わった。kuze 2 票、棄権 1 票。kuzeに決まった。」が目立つ知らせで届く。"""
        rules = everyone_votes_on(group_decision("exile"))

        told = rules.announced_when_decided(_KUZE, _BALLOTS, group_decision_texts(), _EVERYONE, _NOW)

        assert (_named(told.text), told.audience, told.salience.stands_out(), told.kind, told.at) == (
            "投票が終わった。kuze 2 票、棄権 1 票。kuzeに決まった。",
            _EVERYONE,
            True,
            StimulusKindInDeliveryOrder.GROUP_DECISION_ENDED,
            _NOW,
        )

    def test_revealing_ballots_adds_who_voted_for_whom_after_the_result(self) -> None:
        """reveals_ballots が真なら、結果の文のあとに「mori→kuze、sena→kuze、kuzeは棄権。」が続く。"""
        rules = everyone_votes_on(replace(group_decision("exile"), reveals_ballots=True))

        told = rules.announced_when_decided(_KUZE, _BALLOTS, group_decision_texts(), _EVERYONE, _NOW)

        assert _named(told.text) == (
            "投票が終わった。kuze 2 票、棄権 1 票。kuzeに決まった。mori→kuze、sena→kuze、kuzeは棄権。"
        )

    def test_undecided_without_ballots_says_none_were_cast_and_reveals_nothing(self) -> None:
        """票が 1 つも無いまま決まらなければ、reveals_ballots が真でも「投票が終わった。票は 1 つも入らなかった。何も決まらなかった。」だけになる。"""
        rules = everyone_votes_on(replace(group_decision("exile"), reveals_ballots=True))

        told = rules.announced_when_undecided(frozenset(), group_decision_texts(), _EVERYONE, _NOW)

        assert _named(told.text) == "投票が終わった。票は 1 つも入らなかった。何も決まらなかった。"

    def test_undecided_announcement_naming_the_chosen_is_refused(self) -> None:
        """決まらなかったときの文に {chosen} を書くと、選ばれた人がいないので GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            replace(
                everyone_votes_on(group_decision("exile")),
                undecided_announcement=TextWithUnassignedPeople("{chosen}は残った。"),
            )

    def test_decided_announcement_naming_an_unknown_placeholder_is_refused(self) -> None:
        """決まったときの文に {tally} と {chosen} 以外 ({voter}) を書くと GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            replace(
                everyone_votes_on(group_decision("exile")),
                decided_announcement=TextWithUnassignedPeople("{voter}が{chosen}を選んだ。"),
            )


class TestBallotCastNotice:
    """GroupDecisionTexts.ballot_cast_to が、票を入れた人以外の投票する人へ、残りの人数を知らせることを保証する。"""

    def test_other_voters_are_told_how_many_are_left(self) -> None:
        """mori が入れて sena と kuze が残ると、sena と kuze に「まだ 2 人が投票していない。」が届き、mori には届かない。"""
        (told,) = group_decision_texts().ballot_cast_to(_MORI, _EVERYONE, frozenset({_SENA, _KUZE}), _NOW)

        assert (_named(told.text), told.audience, told.kind) == (
            "まだ 2 人が投票していない。",
            frozenset({_SENA, _KUZE}),
            StimulusKindInDeliveryOrder.BALLOT_CAST,
        )

    def test_last_ballot_tells_nothing_because_the_result_follows(self) -> None:
        """最後の 1 票で残りが無くなると、残りの知らせは出さない。"""
        assert group_decision_texts().ballot_cast_to(_MORI, _EVERYONE, frozenset(), _NOW) == ()


class TestChoiceWithdrawnNotice:
    """GroupDecisionTexts.choice_withdrawn_to が、候補から外れた人に入っていた票が戻ったことを、戻された人にだけ知らせることを保証する。"""

    def test_only_voters_whose_ballots_came_back_are_told(self) -> None:
        """mori が候補から外れ、sena の票が戻ると、sena にだけ「moriは投票の候補から外れた。moriに入れた票は戻り、もう一度投票できる。」が届く。"""
        (told,) = group_decision_texts().choice_withdrawn_to(_MORI, frozenset({_SENA}), _NOW)

        assert (_named(told.text), told.audience, told.kind) == (
            "moriは投票の候補から外れた。moriに入れた票は戻り、もう一度投票できる。",
            frozenset({_SENA}),
            StimulusKindInDeliveryOrder.BALLOT_RETURNED,
        )

    def test_ballots_coming_back_wake_those_waiting(self) -> None:
        """票が戻った知らせは目立つ知らせ (Notable) にする。目立つ知らせは待っている人を起こすので、待っていた人も入れ直せる。"""
        (told,) = group_decision_texts().choice_withdrawn_to(_MORI, frozenset({_SENA}), _NOW)

        assert told.salience == Notable()

    def test_no_ballot_came_back_tells_nothing(self) -> None:
        """候補から外れた人に誰も入れていなければ、何も知らせない。"""
        assert group_decision_texts().choice_withdrawn_to(_MORI, frozenset(), _NOW) == ()


class TestGroupDecisionTextsPlaceholders:
    """GroupDecisionTexts が、組み立てに要る名前と数を書き忘れた文を読み込みで断ることを保証する。"""

    def test_ballot_cast_without_the_remaining_count_is_refused(self) -> None:
        """ballot_cast に {remaining} を書かないか、{voter} を書くと GroupDecisionTextPlaceholderException で断る。同じ場所の人は目撃で誰が入れたか分かるので、知らせは人数だけにする。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            replace(group_decision_texts(), ballot_cast=TextWithUnassignedPeople("{voter}が票を入れた。"))
        with pytest.raises(GroupDecisionTextPlaceholderException):
            replace(
                group_decision_texts(),
                ballot_cast=TextWithUnassignedPeople("{voter}が票を入れた。まだ {remaining} 人が投票していない。"),
            )

    @pytest.mark.parametrize(
        ("field", "text"),
        [
            ("choice_withdrawn", "票が戻った。"),
            ("choice_withdrawn", "{choice}への {count} 票が戻った。"),
            ("votes_for", "{choice} 票"),
            ("abstentions", "棄権 {count} 票 {choice}"),
            ("no_ballots", "{count} 票"),
            ("ballot", "{voter}"),
            ("abstainers", "棄権"),
            ("breakdown", "内訳"),
        ],
    )
    def test_text_missing_or_adding_a_placeholder_is_refused(self, field: str, text: str) -> None:
        """集計と内訳の部品の文が、決めたプレースホルダーを欠くか、ほかを足すと GroupDecisionTextPlaceholderException で断る。"""
        with pytest.raises(GroupDecisionTextPlaceholderException):
            replace(group_decision_texts(), **{field: TextWithUnassignedPeople(text)})
