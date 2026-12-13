from __future__ import annotations

from dataclasses import dataclass
from typing import cast, final

import pytest

from ai_rpg_world.game_world.domain.action.action_attempt import (
    ActionAttempt,
    CopresenceRequirement,
    DoesNotUseBody,
    Exertion,
    LivingOnly,
    LivingOrDeparted,
    UsesBody,
    WithCarriedItem,
    WithGroundItem,
    WithPerson,
)
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    EnterSectionAttempt,
    GroundItemPickupAttempt,
    GroupDecisionBallotAttempt,
    HoldItemAttempt,
    ItemDropAttempt,
    ItemHandOverAttempt,
    ItemUseAttempt,
    LeaveSectionAttempt,
    ListeningAttempt,
    PutAwayItemAttempt,
    SpeechAttempt,
    SpotSearchAttempt,
    TendAttempt,
    TravelAttempt,
    WaitAttempt,
)
from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotAllowedInThisStage
from ai_rpg_world.game_world.domain.action.manner import Openly, Stealthily
from ai_rpg_world.game_world.domain.action.offered_action import ActionChoiceKind
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechContent, Whisper
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason, WaitReason
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.declaration.progress import (
    AllActionsAllowed,
    GroupDecisionDeclaration,
    ListedActionsAllowed,
    WorldStageDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.exception.action_exception import (
    BlankSpeechContentException,
    BlankWaitReasonException,
    HandOverToSelfException,
    NothingToHandOverException,
    SpotSearchNotSettledException,
)
from ai_rpg_world.game_world.domain.exception.trigger_exception import (
    ArgumentNotInTriggerException,
    ItemNotInTriggerException,
    SubjectNotInTriggerException,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person import StruckByPerson, WorldHappening
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    GroupDecisionId,
    PersonId,
    WorldStageId,
)
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from ai_rpg_world.game_world.domain.world_progress.group_decision import Abstain, VoteFor
from tests.game_world.domain.whereabouts._builders import section, spot
from tests.game_world.support.action_attempt_for_tests import situation_for_tests
from tests.game_world.support.declarations_for_tests import SectionAccessForTests
from tests.game_world.support.facts_not_read import FACTS_NOT_READ
from tests.game_world.support.world_design_for_tests import compose_world

ALICE = PersonId("alice")
BOB = PersonId("bob")
CAROL = PersonId("carol")
LAMP = ItemInstanceId("lamp_1")
ROPE = ItemInstanceId("rope_1")
CAGE = section("lift_cage", "lift_landing")
EXILE = GroupDecisionDeclaration(
    decision_id=GroupDecisionId("exile"), name=DisplayName("追放"), abstain_allowed=True, reveals_ballots=False
)


@final
class _WorldNotChanged:
    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"this must not change the world: {name}")


@dataclass(frozen=True)
class _Row:
    attempt: ActionAttempt
    kind: ActionKind
    exertion: Exertion
    startable_while_busy: bool
    copresence: tuple[CopresenceRequirement, ...]
    departed_too: bool

    def __str__(self) -> str:
        return self.kind.name


_TABLE = [
    _Row(TravelAttempt(ALICE, spot("shore")), ActionKind.TRAVEL, UsesBody(), False, (), True),
    _Row(
        SpeechAttempt(ALICE, OrdinaryVoice(), SpeechContent("おはよう")),
        ActionKind.SPEAK,
        DoesNotUseBody(),
        True,
        (),
        False,
    ),
    _Row(ListeningAttempt(ALICE), ActionKind.LISTEN, DoesNotUseBody(), False, (), True),
    _Row(WaitAttempt(ALICE, NoReason()), ActionKind.WAIT, DoesNotUseBody(), False, (), True),
    _Row(TendAttempt(ALICE, BOB), ActionKind.TEND, UsesBody(), False, (WithPerson(BOB),), False),
    _Row(
        ItemHandOverAttempt(ALICE, BOB, (LAMP,), Openly()),
        ActionKind.HAND_OVER,
        UsesBody(),
        False,
        (WithPerson(BOB),),
        False,
    ),
    _Row(
        GroundItemPickupAttempt(ALICE, LAMP, Openly()),
        ActionKind.PICK_UP,
        UsesBody(),
        False,
        (WithGroundItem(LAMP),),
        False,
    ),
    _Row(ItemDropAttempt(ALICE, LAMP, Openly()), ActionKind.DROP, UsesBody(), False, (), False),
    _Row(SpotSearchAttempt(ALICE), ActionKind.SEARCH, UsesBody(), False, (), False),
    _Row(ItemUseAttempt(ALICE, LAMP), ActionKind.USE_ITEM, UsesBody(), False, (WithCarriedItem(LAMP),), False),
    _Row(
        EnterSectionAttempt(ALICE, SectionAccessForTests(CAGE, UsesBody())),
        ActionKind.ENTER_SECTION,
        UsesBody(),
        False,
        (),
        False,
    ),
    _Row(
        LeaveSectionAttempt(ALICE, SectionAccessForTests(CAGE, DoesNotUseBody())),
        ActionKind.LEAVE_SECTION,
        DoesNotUseBody(),
        False,
        (),
        False,
    ),
    _Row(HoldItemAttempt(ALICE, LAMP), ActionKind.HOLD, DoesNotUseBody(), False, (), False),
    _Row(PutAwayItemAttempt(ALICE, LAMP), ActionKind.PUT_AWAY, DoesNotUseBody(), False, (), False),
    _Row(
        GroupDecisionBallotAttempt(ALICE, EXILE, VoteFor(BOB)),
        ActionKind.CAST_BALLOT,
        DoesNotUseBody(),
        False,
        (),
        False,
    ),
]


_TOLD = TextWithUnassignedPeople("今できるのは、話すことだけだ。")


def _stage(allowed: frozenset[ActionKind]) -> WorldStageDeclaration:
    return WorldStageDeclaration(
        stage_id=WorldStageId("night"),
        allowed_actions=ListedActionsAllowed(allowed, _TOLD),
    )


class TestPropertiesOfBuiltInAttempts:
    """組み込みの行為の型が、action.md の「行為ごとの性質」の表の値を自分で答えることを保証する。"""

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_its_kind(self, row: _Row) -> None:
        """行為の型は、表の行の ActionKind を kind() で答える。"""
        assert row.attempt.kind() is row.kind

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_whether_it_uses_the_body(self, row: _Row) -> None:
        """行為の型は、表の「体を使う」の列を exertion() で答える。区画の出入りは渡した出入りの宣言の exertion を答える。"""
        assert row.attempt.exertion() == row.exertion

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_whether_it_can_start_while_busy(self, row: _Row) -> None:
        """行為の型は、表の「最中でも始められる」の列を答える。真なのは話すことだけ。"""
        assert row.attempt.can_start_while_busy() is row.startable_while_busy

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_only_waiting_answers_that_it_is_waiting(self, row: _Row) -> None:
        """表のすべての組み込みの行為のうち、is_waiting() が真なのは待つことだけで、残りはすべて偽を答える。"""
        assert row.attempt.is_waiting() is (row.kind is ActionKind.WAIT)

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_whom_or_what_it_must_be_near(self, row: _Row) -> None:
        """行為の型は、表の「近くにいる必要」の列を copresence_requirements() で答える。"""
        assert row.attempt.copresence_requirements() == row.copresence

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_whether_a_departed_person_may_do_it(self, row: _Row) -> None:
        """去った人にもできるのは移動・耳を澄ます・待つだけで、ほかの行為は LivingOnly を答える。"""
        expected = LivingOrDeparted() if row.departed_too else LivingOnly()

        assert row.attempt.actor_requirement() == expected

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_is_allowed_only_in_stages_listing_its_kind(self, row: _Row) -> None:
        """組み込みの行為は、段階の allowed_actions に自分の ActionKind があれば断られず、無ければ段階の言う今できることを持つ NotAllowedInThisStage で断られる。"""
        others = frozenset(ActionKind) - {row.kind}

        assert row.attempt.refusal_in(_stage(frozenset({row.kind}))) is None
        assert row.attempt.refusal_in(_stage(others)) == NotAllowedInThisStage(_TOLD)

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_answers_its_actor_as_the_acting_person(self, row: _Row) -> None:
        """行為の型は、行った人を actor、acting_person()、person_as(ACTOR) で同じく答える。"""
        assert row.attempt.actor == ALICE
        assert row.attempt.acting_person() == ALICE
        assert row.attempt.person_as(SubjectKind.ACTOR) == ALICE

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_built_in_attempts_take_no_arguments(self, row: _Row) -> None:
        """組み込みの行為は引数を持たず、argument() は ArgumentNotInTriggerException を投げる。"""
        with pytest.raises(ArgumentNotInTriggerException):
            row.attempt.argument(ArgumentName("words"))

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_fall_cause_is_struck_by_actor_for_others(self, row: _Row) -> None:
        """行為で傷ついたのが行った人以外なら StruckByPerson(行った人)、行った人自身なら WorldHappening を答える。"""
        assert row.attempt.fall_cause_for(BOB) == StruckByPerson(ALICE)
        assert row.attempt.fall_cause_for(ALICE) == WorldHappening()

    def test_world_without_stages_allows_every_built_in_attempt(self) -> None:
        """段階を宣言しない世界 (NoWorldStages) では、どの組み込みの行為も許される。"""
        assert all(row.attempt.refusal_in(NoWorldStages()) is None for row in _TABLE)

    @pytest.mark.parametrize("row", [row for row in _TABLE if hasattr(type(row.attempt), "_CHOICE")], ids=str)
    def test_its_tool_answers_its_kind_among_built_in_kinds(self, row: _Row) -> None:
        """ツールで選ぶ組み込みの行為は、そのツール (ActionChoiceKind) の built_in_kinds() に自分の ActionKind が入っている。段階がツールを丸ごと許さないかを、この種類で照らすため。"""
        choice = type(row.attempt)._CHOICE  # type: ignore[attr-defined]

        assert row.kind in choice.built_in_kinds() or choice is ActionChoiceKind.INTERACT

    @pytest.mark.parametrize("choice", list(ActionChoiceKind), ids=lambda choice: choice.name)
    def test_every_tool_answers_its_built_in_kinds(self, choice: ActionChoiceKind) -> None:
        """どのツール (ActionChoiceKind) も built_in_kinds() に答え、種類で照らすのは「操作する」以外のツールだけ。"""
        assert (len(choice.built_in_kinds()) == 0) is (choice is ActionChoiceKind.INTERACT)

    @pytest.mark.parametrize("row", _TABLE, ids=str)
    def test_is_done_as_its_own_kind_only(self, row: _Row) -> None:
        """組み込みの行為は、最後に行った行為として自分の ActionKind だけで記録される。"""
        assert row.attempt.done_as() == frozenset({row.kind})

    def test_all_actions_allowed_allows_every_built_in_attempt(self) -> None:
        """段階の allowed_actions が AllActionsAllowed なら、どの組み込みの行為も許される。"""
        stage = WorldStageDeclaration(
            stage_id=WorldStageId("day"),
            allowed_actions=AllActionsAllowed(),
        )

        assert all(row.attempt.refusal_in(stage) is None for row in _TABLE)


class TestWhisperNeedsTheListenerNearby:
    """話すことの近くにいる必要が、声の届き方で変わることを保証する。"""

    def test_whisper_requires_being_with_the_listener(self) -> None:
        """ささやき (Whisper) は相手と同じ場所にいる必要 (WithPerson) を答える。"""
        attempt = SpeechAttempt(ALICE, Whisper(BOB), SpeechContent("内緒だよ"))

        assert attempt.copresence_requirements() == (WithPerson(BOB),)

    @pytest.mark.parametrize("reach", [OrdinaryVoice(BOB), Shout(BOB)], ids=["ordinary_voice", "shout"])
    def test_speaking_aloud_toward_someone_requires_being_with_them(self, reach: OrdinaryVoice | Shout) -> None:
        """ふつうの声でも叫ぶでも、相手 (to) を決めて話すときは、その相手と同じ場所にいる必要 (WithPerson) を答える (#2384)。"""
        attempt = SpeechAttempt(ALICE, reach, SpeechContent("ボブ、こっちだ"))

        assert attempt.copresence_requirements() == (WithPerson(BOB),)

    def test_shout_requires_no_one_nearby(self) -> None:
        """叫ぶ (Shout) は誰の近くにいる必要も答えない。"""
        attempt = SpeechAttempt(ALICE, Shout(), SpeechContent("助けて"))

        assert attempt.copresence_requirements() == ()


class TestSubjectsAndItemsOfBuiltInAttempts:
    """組み込みの行為が、条件と効果の読む主語と品物を、持っているものだけ答えることを保証する。"""

    def test_tend_answers_its_target(self) -> None:
        """介抱 (TendAttempt) は person_as(TARGET) に介抱する相手を答える。"""
        assert TendAttempt(ALICE, BOB).person_as(SubjectKind.TARGET) == BOB

    @pytest.mark.parametrize(
        "attempt",
        [
            ItemUseAttempt(ALICE, LAMP),
            GroundItemPickupAttempt(ALICE, LAMP, Openly()),
            ItemDropAttempt(ALICE, LAMP, Openly()),
            HoldItemAttempt(ALICE, LAMP),
            PutAwayItemAttempt(ALICE, LAMP),
        ],
        ids=lambda attempt: attempt.kind().name,
    )
    def test_attempts_on_one_item_answer_the_item(self, attempt: ActionAttempt) -> None:
        """品物 1 つを扱う行為は、this_item() にその品物を答える。"""
        assert attempt.this_item() == LAMP

    def test_attempt_without_target_raises_for_target(self) -> None:
        """相手のいない行為 (探す) に person_as(TARGET) を尋ねると SubjectNotInTriggerException を投げる。"""
        with pytest.raises(SubjectNotInTriggerException):
            SpotSearchAttempt(ALICE).person_as(SubjectKind.TARGET)

    def test_search_not_settled_cannot_change_the_world(self) -> None:
        """何が見つかるかを決める前 (settled_in の前) の探索で世界を変えようとすると、SpotSearchNotSettledException を投げる。"""
        with pytest.raises(SpotSearchNotSettledException):
            SpotSearchAttempt(ALICE).search(compose_world(), FACTS_NOT_READ, cast(WorldAggregates, _WorldNotChanged()))

    def test_search_not_settled_cannot_tell_what_was_noticed(self) -> None:
        """何が見つかるかを決める前の探索に、本人が知ったことを問うと、黙って「何も無い」と答えず SpotSearchNotSettledException を投げる。"""
        with pytest.raises(SpotSearchNotSettledException):
            SpotSearchAttempt(ALICE).noticed_in(compose_world(), situation_for_tests(), FACTS_NOT_READ)

    def test_hand_over_answers_no_single_item(self) -> None:
        """渡す (ItemHandOverAttempt) は品物を 1 つに決められないので、this_item() は ItemNotInTriggerException を投げる。"""
        attempt = ItemHandOverAttempt(ALICE, BOB, (LAMP, ROPE), Openly())

        with pytest.raises(ItemNotInTriggerException):
            attempt.this_item()

    def test_unanswered_subject_message_names_the_attempt_and_the_kind(self) -> None:
        """探す行為に TARGET を尋ねると、文は「<行為の repr> does not answer TARGET」。"""
        attempt = SpotSearchAttempt(ALICE)

        with pytest.raises(SubjectNotInTriggerException) as raised:
            attempt.person_as(SubjectKind.TARGET)

        assert str(raised.value) == f"{attempt!r} does not answer TARGET"

    def test_unanswered_item_message_names_the_attempt(self) -> None:
        """探す行為に品物を尋ねると、文は「<行為の repr> does not answer the item」。"""
        attempt = SpotSearchAttempt(ALICE)

        with pytest.raises(ItemNotInTriggerException) as raised:
            attempt.this_item()

        assert str(raised.value) == f"{attempt!r} does not answer the item"

    def test_unanswered_argument_message_names_the_attempt_and_the_argument(self) -> None:
        """探す行為に引数 words を尋ねると、文は「<行為の repr> does not answer the argument 'words'」。"""
        attempt = SpotSearchAttempt(ALICE)

        with pytest.raises(ArgumentNotInTriggerException) as raised:
            attempt.argument(ArgumentName("words"))

        assert str(raised.value) == f"{attempt!r} does not answer the argument 'words'"


class TestHandOver:
    """渡す行為 (ItemHandOverAttempt) が、1 人の相手に 1 つ以上の品物を渡すことと、形の誤りを保証する。"""

    def test_requires_being_with_the_recipient(self) -> None:
        """ボブにランプとロープを渡すとき、ボブと一緒にいることだけを求める。"""
        attempt = ItemHandOverAttempt(ALICE, BOB, (LAMP, ROPE), Openly())

        assert attempt.copresence_requirements() == (WithPerson(BOB),)

    def test_recipient_is_the_target(self) -> None:
        """渡す相手のボブは、person_as(TARGET) で答える相手になる。"""
        attempt = ItemHandOverAttempt(ALICE, BOB, (LAMP,), Openly())

        assert attempt.person_as(SubjectKind.TARGET) == BOB

    def test_items_handled_are_the_items_in_the_order_given(self) -> None:
        """渡す品物は、渡した順に items_handled で答える。"""
        attempt = ItemHandOverAttempt(ALICE, BOB, (ROPE, LAMP), Openly())

        assert attempt.items_handled() == (ROPE, LAMP)

    def test_can_be_done_stealthily(self) -> None:
        """渡すことはこっそり (Stealthily) 行える。作るときに断らない。"""
        attempt = ItemHandOverAttempt(ALICE, BOB, (LAMP,), Stealthily())

        assert attempt.manner == Stealthily()

    def test_without_items_raises(self) -> None:
        """渡す品物が 1 つも無いと NothingToHandOverException を投げる。"""
        with pytest.raises(NothingToHandOverException):
            ItemHandOverAttempt(ALICE, BOB, (), Openly())

    def test_handing_over_to_oneself_raises(self) -> None:
        """自分には渡せない。渡す相手を行う人自身にすると、作るときに HandOverToSelfException を投げる。"""
        with pytest.raises(HandOverToSelfException):
            ItemHandOverAttempt(ALICE, ALICE, (LAMP,), Openly())


class TestTextsOfAttempts:
    """話す内容と待つ理由が、空の文を受け付けないことを保証する。"""

    @pytest.mark.parametrize("text", ["", "   "])
    def test_blank_speech_content_raises(self, text: str) -> None:
        """話す内容 (SpeechContent) に空や空白だけの文を渡すと BlankSpeechContentException を投げる。"""
        with pytest.raises(BlankSpeechContentException):
            SpeechContent(text)

    @pytest.mark.parametrize("text", ["", "   "])
    def test_blank_wait_reason_raises(self, text: str) -> None:
        """待つ理由 (WaitReason) に空や空白だけの文を渡すと BlankWaitReasonException を投げる。理由が無いときは NoReason を使う。"""
        with pytest.raises(BlankWaitReasonException):
            WaitReason(text)

    def test_abstain_ballot_is_accepted(self) -> None:
        """投票は棄権 (Abstain) でも作れる。棄権が許されるかは集団の決定の集約が確かめる。"""
        attempt = GroupDecisionBallotAttempt(ALICE, EXILE, Abstain())

        assert attempt.choice == Abstain()
