from __future__ import annotations

from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotAllowedInThisStage
from ai_rpg_world.game_world.domain.declaration.progress import (
    AllActionsAllowed,
    ListedActionsAllowed,
    WorldStageDeclaration,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import InteractionId, WorldStageId

_TOLD = TextWithUnassignedPeople("今できるのは、話すことと投票だけだ。")


def _stage(allowed_actions: frozenset[ActionKind | InteractionId] | AllActionsAllowed) -> WorldStageDeclaration:
    return WorldStageDeclaration(
        stage_id=WorldStageId("night"),
        allowed_actions=(
            allowed_actions
            if isinstance(allowed_actions, AllActionsAllowed)
            else ListedActionsAllowed(allowed_actions, _TOLD)
        ),
    )


class TestAllowedActions:
    """WorldStageDeclaration.allowed_actions が、行為の種類と操作の名前の両方で許す行為を表せることを保証する。"""

    def test_mixes_action_kinds_and_interaction_ids(self) -> None:
        """行為の種類 (ActionKind) と操作の名前 (InteractionId) を混ぜた集合を持てる。"""
        allowed = frozenset({ActionKind.SPEAK, InteractionId("bite")})

        assert _stage(allowed).allowed_actions == ListedActionsAllowed(allowed, _TOLD)


class TestWorldStageDeclarationAsKey:
    """WorldStageDeclaration が、条件・効果で比べたり集合に入れたりできることを保証する。"""

    def test_declarations_with_same_fields_are_equal_and_hash_alike(self) -> None:
        """同じ欄を持つ 2 つの WorldStageDeclaration は等しく、集合では 1 つにまとまる。"""
        first = _stage(frozenset({ActionKind.CAST_BALLOT}))
        second = _stage(frozenset({ActionKind.CAST_BALLOT}))

        assert first == second
        assert len({first, second}) == 1


class TestRefusalOf:
    """WorldStageDeclaration.refusal_of が、allowed_actions に無い行為を、段階の言う今できることを持つ NotAllowedInThisStage で断ることを保証する。"""

    def test_action_kind_listed_is_not_refused(self) -> None:
        """allowed_actions に SPEAK があれば、SPEAK は断らず、TRAVEL は今できることを持つ NotAllowedInThisStage で断る。"""
        stage = _stage(frozenset({ActionKind.SPEAK}))

        assert stage.refusal_of(ActionKind.SPEAK) is None
        assert stage.refusal_of(ActionKind.TRAVEL) == NotAllowedInThisStage(_TOLD)

    def test_interaction_listed_is_not_refused(self) -> None:
        """allowed_actions に InteractionId("bite") があれば、"bite" は断らず、"vote" は NotAllowedInThisStage で断る。"""
        stage = _stage(frozenset({InteractionId("bite")}))

        assert stage.refusal_of(InteractionId("bite")) is None
        assert stage.refusal_of(InteractionId("vote")) == NotAllowedInThisStage(_TOLD)

    def test_interaction_kind_does_not_allow_any_interaction_by_itself(self) -> None:
        """allowed_actions に INTERACT_WITH_PERSON があっても、作者の操作は InteractionId で照らすので "bite" は断る。"""
        stage = _stage(frozenset({ActionKind.INTERACT_WITH_PERSON}))

        assert stage.refusal_of(InteractionId("bite")) == NotAllowedInThisStage(_TOLD)

    def test_all_actions_allowed_refuses_no_kind_and_no_interaction(self) -> None:
        """allowed_actions が AllActionsAllowed なら、どの ActionKind も InteractionId も断らない。"""
        stage = _stage(AllActionsAllowed())

        assert all(stage.refusal_of(kind) is None for kind in ActionKind)
        assert stage.refusal_of(InteractionId("bite")) is None


class TestRefusalOfEvery:
    """WorldStageDeclaration.refusal_of_every が、渡した行為の種類を 1 つも許さないときだけ断ることを保証する (ツールを丸ごと許さないかの判定)。"""

    def test_refuses_when_no_kind_is_allowed(self) -> None:
        """SPEAK だけを許す段階に (ENTER_SECTION, LEAVE_SECTION) を問うと、今できることを持つ NotAllowedInThisStage で断る。"""
        stage = _stage(frozenset({ActionKind.SPEAK}))

        assert stage.refusal_of_every((ActionKind.ENTER_SECTION, ActionKind.LEAVE_SECTION)) == NotAllowedInThisStage(
            _TOLD
        )

    def test_does_not_refuse_when_one_kind_is_allowed(self) -> None:
        """LEAVE_SECTION を許す段階に (ENTER_SECTION, LEAVE_SECTION) を問うと、1 つでも許すので断らない。"""
        stage = _stage(frozenset({ActionKind.LEAVE_SECTION}))

        assert stage.refusal_of_every((ActionKind.ENTER_SECTION, ActionKind.LEAVE_SECTION)) is None

    def test_does_not_refuse_an_empty_tuple(self) -> None:
        """種類で照らさないツール (操作する) の空の組を問うと、断らない。"""
        assert _stage(frozenset({ActionKind.SPEAK})).refusal_of_every(()) is None


class TestWorldStageDeclarationIsDeclared:
    """WorldStageDeclaration.is_declared が、段階を宣言した世界であることを答えることを保証する。"""

    def test_is_declared(self) -> None:
        """段階の宣言は、段階が宣言されているかを問われると、宣言されていると答える。"""
        assert _stage(AllActionsAllowed()).is_declared()
