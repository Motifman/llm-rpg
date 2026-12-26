from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import ActionOutcomeForActor, UnsummarizedAction
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, PreconditionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    AttackMonsterAttempt,
    EnterSectionAttempt,
    GroundItemPickupAttempt,
    GroupDecisionBallotAttempt,
    HoldItemAttempt,
    ItemDropAttempt,
    ItemHandOverAttempt,
    ItemUseAttempt,
    LeaveSectionAttempt,
    PutAwayItemAttempt,
    SpotSearchAttempt,
    TendAttempt,
    TravelAttempt,
)
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy, NotCarrying, TooTired
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import HiddenFailure
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    ItemSpecId,
    MonsterId,
    PersonId,
    SpotId,
    SpotSectionId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.world_progress.group_decision import Abstain, VoteFor
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.world_design_for_tests import access_to, compose_world, group_decision, item_spec, nouns

_ALICE = PersonId("alice")
_LAMP = item_spec("lamp")
_LAMP_1 = ItemInstanceId("lamp_1")
_DESIGN = compose_world(nouns(item_specs=(_LAMP,)))
_REFUSAL = ActionRefusal(
    attempt=ItemDropAttempt(_ALICE, _LAMP_1),
    reason=NotCarrying(),
    text=TextWithUnassignedPeople("持っていない。").about({}),
)


def _situation(item_specs: dict[ItemInstanceId, ItemSpecId]) -> ActorSituation:
    return ActorSituation(at_spot=SpotId("hall"), actor_as=PersonBody(_ALICE), item_specs=item_specs)


class TestOutcomeForActorOfRefusal:
    """ActionRefusal.outcome_for_actor が、断りの文と、断った時点で品物を引けるかで決まる要約を、1 つの値として返すことを保証する。"""

    def test_refusal_with_every_item_known_is_summarized_with_its_name(self) -> None:
        """断った時点でランプの種類を引けるとき、結末は断りの文と、ランプの名前を当てた要約を持つ。"""
        situation = _situation({_LAMP_1: _LAMP.item_spec_id})

        outcome = _REFUSAL.outcome_for_actor(_DESIGN, situation)

        assert outcome == ActionOutcomeForActor(
            noticed=_REFUSAL.text, summary=TextWithUnassignedPeople("dropした lamp").about({})
        )

    def test_refusal_with_an_item_gone_has_no_summary(self) -> None:
        """断った時点でランプがもう世界に無く種類を引けないとき、結末は断りの文と UnsummarizedAction を持つ。"""
        outcome = _REFUSAL.outcome_for_actor(_DESIGN, _situation({}))

        assert outcome == ActionOutcomeForActor(noticed=_REFUSAL.text, summary=UnsummarizedAction())


class TestReasonCodeOfRefusal:
    """ActionRefusal.reason_code が、断りの理由の 3 種類を、run の集計で読める 1 つの文字列にすることを保証する。"""

    def test_common_rule_refusal_is_named_by_its_kind(self) -> None:
        """持っていない品物を置こうとして共通の規則 (NotCarrying) で断られると、理由は NOT_CARRYING になる。"""
        assert _REFUSAL.reason_code() == "NOT_CARRYING"

    def test_precondition_refusal_is_put_together_as_precondition(self) -> None:
        """前提条件で断られると、どの条件が満たされなかったかによらず、理由は PRECONDITION になる。"""
        refusal = ActionRefusal(
            attempt=_REFUSAL.attempt,
            reason=PreconditionRefusal(HiddenFailure(ConditionPath.root())),
            text=_REFUSAL.text,
        )

        assert refusal.reason_code() == "PRECONDITION"

    def test_world_state_refusal_is_named_by_its_error_code(self) -> None:
        """世界の状態で断られると、理由はその断りの error_code になる。"""
        refusal = ActionRefusal(
            attempt=_REFUSAL.attempt,
            reason=WorldStateRefusal(RefusalCode("GAME_WORLD.ITEM_NOT_FOUND")),
            text=_REFUSAL.text,
        )

        assert refusal.reason_code() == "GAME_WORLD.ITEM_NOT_FOUND"


_MINE_VILLAGE = Path(__file__).parents[4] / "data" / "scenarios" / "mine_village_v2.yaml"


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class TestRefusedTravelSummary:
    """断られた移動の要約が、出発したとは読めない「「行き先」へ向かおうとした」になることを保証する。"""

    def _refused_travel(self, design: WorldDesign) -> ActionRefusal:
        return ActionRefusal(
            attempt=TravelAttempt(_ALICE, design.nouns.spot_of(SpotId("well"))),
            reason=TooTired(),
            text=TextWithUnassignedPeople("疲れ切っていて、体が言うことを聞かなかった。").about({}),
        )

    def test_refused_travel_from_a_spot_reads_as_trying_to_go(self, mine_village: WorldDesign) -> None:
        """山村 v2 で事務所から井戸へ行こうとして疲れで断られると、要約は「「井戸」へ向かおうとした」になる。"""
        situation = ActorSituation(at_spot=SpotId("company_office"), actor_as=PersonBody(_ALICE), item_specs={})

        outcome = self._refused_travel(mine_village).outcome_for_actor(mine_village, situation)

        assert isinstance(outcome.summary, TextAboutPeople)
        assert outcome.summary.template.template == "「井戸」へ向かおうとした"

    def test_refused_travel_while_not_at_any_spot_is_still_summarized(self, mine_village: WorldDesign) -> None:
        """どの場所にもいないとき (道の途中) に断られても、出発した場所を引かずに「「井戸」へ向かおうとした」と書ける。"""
        situation = ActorSituation(at_spot=NotAtSpot(), actor_as=PersonBody(_ALICE), item_specs={})

        outcome = self._refused_travel(mine_village).outcome_for_actor(mine_village, situation)

        assert isinstance(outcome.summary, TextAboutPeople)
        assert outcome.summary.template.template == "「井戸」へ向かおうとした"


_SAYO = PersonId("sayo")
_DOING = TextWithUnassignedPeople("手が離せなかった。").about({})
_LAMP_IN_HAND = ItemInstanceId("lamp_in_hand")
_CAGE = SpotSectionId("cage")


def _refusable_built_in_acts(design: WorldDesign) -> dict[str, ActionAttempt]:
    cage = access_to(design.nouns.section_of(_CAGE))
    exile = group_decision("exile")
    return {
        "tend": TendAttempt(_ALICE, _SAYO),
        "hand_over": ItemHandOverAttempt(_ALICE, _SAYO, (_LAMP_IN_HAND,)),
        "pick_up": GroundItemPickupAttempt(_ALICE, _LAMP_IN_HAND),
        "drop": ItemDropAttempt(_ALICE, _LAMP_IN_HAND),
        "search": SpotSearchAttempt(_ALICE),
        "use_item": ItemUseAttempt(_ALICE, _LAMP_IN_HAND),
        "hold": HoldItemAttempt(_ALICE, _LAMP_IN_HAND),
        "put_away": PutAwayItemAttempt(_ALICE, _LAMP_IN_HAND),
        "cast_ballot": GroupDecisionBallotAttempt(_ALICE, exile, Abstain()),
        "vote_for": GroupDecisionBallotAttempt(_ALICE, exile, VoteFor(_SAYO)),
        "enter_section": EnterSectionAttempt(_ALICE, cage),
        "leave_section": LeaveSectionAttempt(_ALICE, cage),
        "attack_monster": AttackMonsterAttempt(_ALICE, MonsterId("beast"), DisplayName("獣")),
    }


_REFUSED_AND_DONE = {
    "tend": ("「{target}」を介抱しようとした", "「{target}」を介抱した"),
    "hand_over": ("「{target}」に「カンテラ」を渡そうとした", "「{target}」に「カンテラ」を渡した"),
    "pick_up": ("「カンテラ」を拾おうとした", "「カンテラ」を拾った"),
    "drop": ("「カンテラ」を地面に置こうとした", "「カンテラ」を地面に置いた"),
    "search": ("この場所を探索しようとした", "この場所を探索した"),
    "use_item": ("「カンテラ」を使おうとした", "「カンテラ」を使った"),
    "hold": ("「カンテラ」を手に持とうとした", "「カンテラ」を手に持った"),
    "put_away": ("「カンテラ」をしまおうとした", "「カンテラ」をしまった"),
    "cast_ballot": ("投票しようとした", "投票した"),
    "vote_for": ("「{target}」へ投票しようとした", "「{target}」へ投票した"),
    "enter_section": ("昇降機の籠へ位置を移そうとした", "昇降機の籠へ位置を移した"),
    "leave_section": ("「昇降機の籠」から出ようとした", "「昇降機の籠」から出た"),
    "attack_monster": ("「獣」に打ちかかろうとした", "「獣」に打ちかかった"),
}


class TestRefusedBuiltInActsReadAsAttempts:
    """断られうる組み込みの行為が、断られたときは本人の要約で「〜しようとした」と読め、うまくいったときの要約と見ていた人への知らせは変わらないことを、山村 v2 の文で保証する (#2760)。"""

    @pytest.fixture(scope="class")
    def acts(self, mine_village: WorldDesign) -> dict[str, ActionAttempt]:
        return _refusable_built_in_acts(mine_village)

    @pytest.fixture(scope="class")
    def situation(self) -> ActorSituation:
        return ActorSituation(
            at_spot=SpotId("company_office"),
            actor_as=PersonBody(_ALICE),
            item_specs={_LAMP_IN_HAND: ItemSpecId("lamp")},
        )

    @pytest.mark.parametrize("act", sorted(_REFUSED_AND_DONE))
    def test_refused_act_is_summarized_as_an_attempt(
        self, mine_village: WorldDesign, acts: dict[str, ActionAttempt], situation: ActorSituation, act: str
    ) -> None:
        """手が離せずに断られると、本人の要約は表の左の「〜しようとした」になる。"""
        refusal = ActionRefusal(attempt=acts[act], reason=Busy(_DOING), text=_DOING)

        summary = refusal.outcome_for_actor(mine_village, situation).summary

        assert isinstance(summary, TextAboutPeople)
        assert summary.template.template == _REFUSED_AND_DONE[act][0]

    @pytest.mark.parametrize("act", sorted(_REFUSED_AND_DONE))
    def test_act_done_is_summarized_as_before(
        self, mine_village: WorldDesign, acts: dict[str, ActionAttempt], situation: ActorSituation, act: str
    ) -> None:
        """うまくいった行為の本人の要約は、表の右の済んだ形のままでいる。"""
        assert acts[act].summary_in(mine_village, situation).template.template == _REFUSED_AND_DONE[act][1]

    @pytest.mark.parametrize("act", sorted(_REFUSED_AND_DONE))
    def test_witnesses_are_told_nothing_of_the_refused_act(
        self, mine_village: WorldDesign, acts: dict[str, ActionAttempt], situation: ActorSituation, act: str
    ) -> None:
        """世界の状態で断られても、見ていた人には何も届かない。断られたときの要約は本人にだけ出る。"""
        refusal = ActionRefusal(
            attempt=acts[act], reason=WorldStateRefusal(RefusalCode("GAME_WORLD.ITEM_NOT_CARRIED")), text=_DOING
        )

        told = refusal.stimuli_at(
            mine_village, situation.item_specs, SpotId("company_office"), PersonBody(_ALICE), WorldTick(0)
        )

        assert told == ()
