from __future__ import annotations

import pytest

from ai_rpg_world.game_world.application.world_store import AggregateWithMemento
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.world_consistency import WorldProgressTookEffect
from ai_rpg_world.game_world.domain.world_progress import GroupDecision, VoteFor, WorldStage
from tests.game_world.application.world_for_handler_tests import WORLD, WiredWorld, healthy
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START, everyone_votes_on
from tests.game_world.support.world_design_for_tests import (
    character,
    compose_world,
    group_decision,
    nouns,
    spot,
    world_stage,
)

AKI = PersonId("aki")
HARU = PersonId("haru")
EXILE = group_decision("exile")
FREE_TIME = world_stage("free_time")
MEETING = world_stage("meeting")
NOW = WorldTick(0)


def _check(
    *,
    exile_decided: bool = False,
    result_took_effect: bool = True,
    stage_entered: bool = False,
    stage_took_effect: bool = True,
    with_stages: bool = True,
) -> None:
    design = compose_world(
        nouns(
            spots=[spot("square")],
            characters=[character(person.value, "square") for person in (AKI, HARU)],
            group_decisions=[EXILE],
            world_stages=[FREE_TIME, MEETING] if with_stages else [],
        ),
        group_decision_rules=[everyone_votes_on(EXILE)],
        initial_stage=FREE_TIME if with_stages else NoWorldStages(),
    )
    exile = GroupDecision.not_started(EXILE)
    exile.start(frozenset({AKI}), frozenset({HARU}), NoActingPerson(), frozenset(), ANONYMOUS_START)
    if exile_decided:
        exile.cast(AKI, VoteFor(HARU))
        if result_took_effect:
            exile.note_result_took_effect()
    aggregates: list[AggregateWithMemento] = [exile, healthy(AKI), healthy(HARU)]
    if with_stages:
        stage = WorldStage.from_initial_stage(WORLD, FREE_TIME, NOW)
        if stage_entered:
            stage.enter(MEETING, WorldTick(1))
            if stage_took_effect:
                stage.note_changes_took_effect(stage.changes_awaiting_effect())
        aggregates.append(stage)
    world = WiredWorld(design, *aggregates)
    world.read(lambda session: WorldProgressTookEffect.require(session.facts()))


class TestWorldProgressTookEffect:
    """WorldProgressTookEffect.require が、締まったのに結果を当てていない投票と、入ったのに効果を当てていない段階を並べて止めることを保証する。"""

    def test_world_whose_results_and_stage_changes_took_effect_passes(self) -> None:
        """投票が決まって結果を当て、話し合いに入って効果を当てた世界は、止めない。"""
        _check(exile_decided=True, stage_entered=True)

    def test_open_vote_and_unchanged_stage_pass(self) -> None:
        """投票が開いたままで段階も変わっていない世界は、止めない。"""
        _check()

    def test_world_without_stages_passes(self) -> None:
        """段階を宣言していない世界は、段階を確かめずに通す。"""
        _check(with_stages=False)

    def test_vote_closed_without_its_result_taking_effect_is_stopped(self) -> None:
        """アキがハルに入れて決まったのに結果を当てていない世界は、exile を名指しして WorldInconsistentException で止める。"""
        with pytest.raises(WorldInconsistentException, match="exile is closed but its result has not taken effect"):
            _check(exile_decided=True, result_took_effect=False)

    def test_stage_entered_without_its_effects_taking_effect_is_stopped(self) -> None:
        """話し合いに入ったのに効果を当てていない世界は、meeting を名指しして WorldInconsistentException で止める。"""
        with pytest.raises(WorldInconsistentException, match="world stage meeting is entered but"):
            _check(stage_entered=True, stage_took_effect=False)

    def test_both_gaps_are_listed_together(self) -> None:
        """結果を当てていない投票と、効果を当てていない段階が両方あると、2 つを 1 つの例外に並べる。"""
        with pytest.raises(WorldInconsistentException, match="exile is closed.*; world stage meeting"):
            _check(exile_decided=True, result_took_effect=False, stage_entered=True, stage_took_effect=False)
