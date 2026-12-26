from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.common_rule_refusal import (
    ActorCannotAct,
    Busy,
    CommonRuleRefusalKind,
    NoOneFoundInTheDark,
    NotAllowedInThisStage,
    NotTogether,
    OutOfReach,
    TooTired,
)
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import FailureReason, HiddenFailure, NoText
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.declaration.refusal_texts import RefusalTexts
from ai_rpg_world.game_world.domain.exception.action_exception import (
    BlankRefusalCodeException,
    MissingCommonRuleRefusalTextException,
    UnknownPersonInRefusalTextException,
)
from ai_rpg_world.game_world.domain.exception.whereabouts_exception import SectionFullException
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import PersonId

ALICE = PersonId("alice")
HIDDEN = TextWithUnassignedPeople("今はできない。")
UNLISTED = TextWithUnassignedPeople("うまくいかなかった。")
BOB = PersonId("bob")
SECTION_FULL = RefusalCode("GAME_WORLD.WHEREABOUTS.SECTION_FULL")
SEARCHING = TextAboutPeople(TextWithUnassignedPeople("この場所を探している"), {})


def _common_rules(**overrides: str) -> dict[CommonRuleRefusalKind, TextWithUnassignedPeople]:
    texts = {kind: TextWithUnassignedPeople(f"{kind.name} のためできない。") for kind in CommonRuleRefusalKind}
    for name, text in overrides.items():
        texts[CommonRuleRefusalKind[name]] = TextWithUnassignedPeople(text)
    return texts


class TestCommonRuleKinds:
    """共通の決まりの断りの型が、断りの文の表を引く種類を自分で答えることを保証する。"""

    @pytest.mark.parametrize(
        ("refusal", "kind"),
        [
            (ActorCannotAct(), CommonRuleRefusalKind.ACTOR_CANNOT_ACT),
            (Busy(SEARCHING), CommonRuleRefusalKind.BUSY),
            (NotTogether(), CommonRuleRefusalKind.NOT_TOGETHER),
            (OutOfReach(), CommonRuleRefusalKind.OUT_OF_REACH),
            (TooTired(), CommonRuleRefusalKind.TOO_TIRED),
            (
                NotAllowedInThisStage(TextWithUnassignedPeople("話すだけだ。")),
                CommonRuleRefusalKind.NOT_ALLOWED_IN_THIS_STAGE,
            ),
            (NoOneFoundInTheDark(), CommonRuleRefusalKind.NO_ONE_FOUND_IN_THE_DARK),
        ],
        ids=lambda value: type(value).__name__,
    )
    def test_each_refusal_answers_its_kind(self, refusal: object, kind: CommonRuleRefusalKind) -> None:
        """断りの型ごとに、対応する CommonRuleRefusalKind を kind() で答える。"""
        assert refusal.kind() is kind  # type: ignore[attr-defined]


class TestRefusalTexts:
    """RefusalTexts が、共通の決まりの断りの文を、行った人を当てた TextAboutPeople で返すことを保証する。"""

    def test_text_for_common_rule_assigns_the_actor(self) -> None:
        """{actor} を書いた文は、行った人の PersonId を当てた TextAboutPeople で返る。"""
        texts = RefusalTexts(
            common_rules=_common_rules(BUSY="{actor}は手が離せない。"),
            world_state={},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )

        assert texts.common_rule_text(Busy(SEARCHING), ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("{actor}は手が離せない。"), {"actor": ALICE}
        )

    def test_text_without_placeholder_assigns_no_one(self) -> None:
        """人を書いていない文は、誰も当てずにそのまま返る。"""
        texts = RefusalTexts(
            common_rules=_common_rules(TOO_TIRED="疲れすぎて動けない。"),
            world_state={},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )

        assert texts.common_rule_text(TooTired(), ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("疲れすぎて動けない。"), {}
        )

    def test_stage_refusal_follows_common_text_with_what_the_stage_allows(self) -> None:
        """段階が許さない行為の断りは、共通の文「今は、それはできなかった。」のあとに、段階の宣言が言う今できること「今できるのは、話すことと投票だけだ。」を続ける。"""
        texts = RefusalTexts(
            common_rules=_common_rules(NOT_ALLOWED_IN_THIS_STAGE="今は、それはできなかった。"),
            world_state={},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )
        refusal = NotAllowedInThisStage(TextWithUnassignedPeople("今できるのは、話すことと投票だけだ。"))

        assert texts.common_rule_text(refusal, ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("今は、それはできなかった。今できるのは、話すことと投票だけだ。"), {}
        )

    def test_busy_refusal_says_what_the_actor_is_in_the_middle_of(self) -> None:
        """BUSY の文「{doing}最中で、手が離せなかった。」の {doing} には、断られた人がしている途中のこと「この場所を探している」が入る。"""
        texts = RefusalTexts(
            common_rules=_common_rules(BUSY="{doing}最中で、手が離せなかった。"),
            world_state={},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )

        assert texts.common_rule_text(Busy(SEARCHING), ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("この場所を探している最中で、手が離せなかった。"), {}
        )

    def test_busy_refusal_keeps_the_people_named_in_what_the_actor_is_doing(self) -> None:
        """していることが人を名指すとき (「{target}」を介抱している)、BUSY の文はその人の穴を残し、{actor} と並べて当てる。"""
        texts = RefusalTexts(
            common_rules=_common_rules(BUSY="{actor}は{doing}最中で、手が離せなかった。"),
            world_state={},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )
        tending = TextAboutPeople(TextWithUnassignedPeople("「{target}」を介抱している"), {"target": BOB})

        assert texts.common_rule_text(Busy(tending), ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("{actor}は「{target}」を介抱している最中で、手が離せなかった。"),
            {"actor": ALICE, "target": BOB},
        )

    def test_doing_outside_the_busy_text_raises(self) -> None:
        """{doing} は BUSY の文にだけ書ける。ほかの共通の決まりの文に書くと、作るときに UnknownPersonInRefusalTextException を投げる。"""
        with pytest.raises(UnknownPersonInRefusalTextException):
            RefusalTexts(
                common_rules=_common_rules(TOO_TIRED="{doing}最中で、疲れ切っていた。"),
                world_state={},
                hidden=HIDDEN,
                unlisted=UNLISTED,
            )

    def test_missing_common_rule_text_raises(self) -> None:
        """共通の決まりの種類のうち 1 つでも文が無いと、作るときに MissingCommonRuleRefusalTextException を投げる。"""
        common_rules = _common_rules()
        del common_rules[CommonRuleRefusalKind.OUT_OF_REACH]

        with pytest.raises(MissingCommonRuleRefusalTextException):
            RefusalTexts(common_rules=common_rules, world_state={}, hidden=HIDDEN, unlisted=UNLISTED)

    @pytest.mark.parametrize("where", ["common_rules", "world_state", "hidden", "unlisted"])
    def test_person_other_than_actor_raises(self, where: str) -> None:
        """どの文にも {actor} 以外の人 ({target} など) を書くと、作るときに UnknownPersonInRefusalTextException を投げる。"""
        bad = TextWithUnassignedPeople("{target}が遠い。")
        common_rules = _common_rules()
        world_state = {RefusalCode("GAME_WORLD.WHEREABOUTS.SECTION_FULL"): TextWithUnassignedPeople("満員だ。")}
        hidden = HIDDEN
        unlisted = UNLISTED
        if where == "common_rules":
            common_rules[CommonRuleRefusalKind.NOT_TOGETHER] = bad
        elif where == "world_state":
            world_state[RefusalCode("GAME_WORLD.WHEREABOUTS.SECTION_FULL")] = bad
        elif where == "hidden":
            hidden = bad
        else:
            unlisted = bad

        with pytest.raises(UnknownPersonInRefusalTextException):
            RefusalTexts(common_rules=common_rules, world_state=world_state, hidden=hidden, unlisted=unlisted)


class TestWorldStateText:
    """RefusalTexts.world_state_text が、集約の断りの文を表から引き、表に無い理由には unlisted の文を返すことを保証する。"""

    def test_listed_code_returns_its_text_with_actor(self) -> None:
        """表に書いた RefusalCode は、その文に行った人を当てて返る。"""
        texts = RefusalTexts(
            common_rules=_common_rules(),
            world_state={SECTION_FULL: TextWithUnassignedPeople("{actor}の乗る場所が無い。")},
            hidden=HIDDEN,
            unlisted=UNLISTED,
        )

        assert texts.world_state_text(SECTION_FULL, ALICE) == TextAboutPeople(
            TextWithUnassignedPeople("{actor}の乗る場所が無い。"), {"actor": ALICE}
        )

    def test_unlisted_code_returns_unlisted_text(self) -> None:
        """表に無い RefusalCode は、hidden ではなく unlisted の文で返る。"""
        texts = RefusalTexts(common_rules=_common_rules(), world_state={}, hidden=HIDDEN, unlisted=UNLISTED)

        assert texts.world_state_text(SECTION_FULL, ALICE) == TextAboutPeople(UNLISTED, {})


class TestPreconditionText:
    """RefusalTexts.precondition_text が、作者の条件の理由を文にし、伏せた理由には hidden の文を返すことを保証する。"""

    def test_failure_reason_with_text_returns_authored_text(self) -> None:
        """文のある FailureReason は、作者の文がそのまま返る。"""
        authored = TextAboutPeople(TextWithUnassignedPeople("{actor}は鍵を持っていない。"), {"actor": ALICE})
        texts = RefusalTexts(common_rules=_common_rules(), world_state={}, hidden=HIDDEN, unlisted=UNLISTED)

        assert texts.precondition_text(FailureReason(ConditionPath.root(), authored), ALICE) == authored

    def test_hidden_failure_returns_hidden_text(self) -> None:
        """HiddenFailure は、hidden の文で返る。"""
        texts = RefusalTexts(common_rules=_common_rules(), world_state={}, hidden=HIDDEN, unlisted=UNLISTED)

        assert texts.precondition_text(HiddenFailure(ConditionPath.root()), ALICE) == TextAboutPeople(HIDDEN, {})

    def test_failure_reason_without_text_returns_hidden_text(self) -> None:
        """文の無い FailureReason (NoText) は、hidden の文で返る。"""
        texts = RefusalTexts(common_rules=_common_rules(), world_state={}, hidden=HIDDEN, unlisted=UNLISTED)

        assert texts.precondition_text(FailureReason(ConditionPath.root(), NoText()), ALICE) == TextAboutPeople(
            HIDDEN, {}
        )


class TestRefusalCode:
    """RefusalCode が、集約の投げたドメイン例外の error_code を包むことを保証する。"""

    def test_of_exception_wraps_its_error_code(self) -> None:
        """ドメイン例外から作ると、その例外の error_code を持つ。"""
        assert RefusalCode.of(SectionFullException("cage is full")) == RefusalCode(SectionFullException.error_code)

    @pytest.mark.parametrize("value", ["", "  "])
    def test_blank_code_raises(self, value: str) -> None:
        """空や空白だけの文字列から作ると BlankRefusalCodeException を投げる。"""
        with pytest.raises(BlankRefusalCodeException):
            RefusalCode(value)
