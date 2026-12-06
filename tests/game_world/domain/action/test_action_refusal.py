from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import ActionOutcomeForActor, UnsummarizedAction
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, PreconditionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.action.built_in_attempts import ItemDropAttempt, TravelAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotCarrying, TooTired
from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import HiddenFailure
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import ItemSpecId, PersonId, SpotId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.world_design_for_tests import compose_world, item_spec, nouns

_ALICE = PersonId("alice")
_LAMP = item_spec("lamp")
_LAMP_1 = ItemInstanceId("lamp_1")
_DESIGN = compose_world(nouns(item_specs=(_LAMP,)))
_REFUSAL = ActionRefusal(
    attempt=ItemDropAttempt(_ALICE, _LAMP_1, Openly()),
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
