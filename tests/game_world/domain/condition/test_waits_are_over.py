"""何かが起きてからの時間を待つ条件だけが、待ち終えたとみなした事実 (WorldFacts.as_if_waits_were_over) で真になることを保証する (#2702)。"""

from __future__ import annotations

import inspect
from dataclasses import fields

import pytest

from ai_rpg_world.game_world.domain.action.refusal_code import NoRefusal
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.happening_conditions import TicksSinceHappeningAtLeastCondition
from ai_rpg_world.game_world.domain.condition.item_conditions import ItemAgeAtLeastCondition
from ai_rpg_world.game_world.domain.condition.latest_action_conditions import (
    SinceLastDone,
    TicksSinceLastActionAtLeastCondition,
)
from ai_rpg_world.game_world.domain.condition.leaf_condition import LeafCondition
from ai_rpg_world.game_world.domain.condition.subject import Anyone, ThisItem
from ai_rpg_world.game_world.domain.condition.world_time_conditions import (
    TickAtLeastCondition,
    TickModuloCondition,
    TicksInWorldStageAtLeastCondition,
)
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import Ticks, WorldTick
from ai_rpg_world.game_world.domain.world_progress import WorldStage
from tests.game_world.domain.condition._builders import ALICE, WORLD, world
from tests.game_world.domain.condition.test_happening_conditions import _LANDSLIDE
from tests.game_world.domain.condition.test_item_and_argument_conditions import _world_with_torch_from
from tests.game_world.domain.condition.test_latest_action_conditions import _DAY, _NIGHT
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests, situation_for_tests
from tests.game_world.support.world_in_memory import world_in_memory

_BY_ALICE = ActionAttemptForTests(actor_id=ALICE)


class TestWaitsAreOver:
    """待つ長さを宣言した条件が、足りない時間だけを満たされたとみなし、まだ起きていないことまでは満たさないことを保証する。"""

    def test_ticks_since_an_action(self) -> None:
        """tick 0 に alice が探したすぐあと、誰かが探してから 5 tick の条件は偽で、待ち終えたとみなすと真。"""
        a_world = world()
        searched = ActionAttemptForTests(actor_id=ALICE, action_kind=ActionKind.SEARCH)
        a_world.latest_actions().note(searched, situation_for_tests(), PeopleWhoWereThere(), WorldTick(0))
        condition = TicksSinceLastActionAtLeastCondition(
            who=Anyone(), action=ActionKind.SEARCH, ticks=Ticks(5), since=SinceLastDone(), failure_text=NoText()
        )

        assert not condition.holds(a_world.facts(), _BY_ALICE)
        assert condition.holds(a_world.facts().as_if_waits_were_over(), _BY_ALICE)

    def test_ticks_since_a_happening_needs_the_happening_itself(self) -> None:
        """崖崩れが起きてから 5 tick の条件は、待ち終えたとみなしても、一度も起きていなければ偽。tick 0 に起きていれば真。"""
        condition = TicksSinceHappeningAtLeastCondition(
            happening=_LANDSLIDE.happening_id, ticks=Ticks(5), failure_text=NoText()
        )
        a_world = world()
        never_fired = condition.holds(a_world.facts().as_if_waits_were_over(), _BY_ALICE)
        a_world.scenario_progress().note_happening_fired(
            _LANDSLIDE, WorldTick(0), frozenset(), PeopleWhoWereThere(), NoRefusal()
        )

        assert (never_fired, condition.holds(a_world.facts(), _BY_ALICE)) == (False, False)
        assert condition.holds(a_world.facts().as_if_waits_were_over(), _BY_ALICE)

    def test_ticks_from_the_start_of_the_world(self) -> None:
        """tick 9 からの条件は、tick 0 では偽で、待ち終えたとみなすと真。"""
        condition = TickAtLeastCondition(WorldTick(9), NoText())

        assert not condition.holds(world().facts(), _BY_ALICE)
        assert condition.holds(world().facts().as_if_waits_were_over(), _BY_ALICE)

    def test_ticks_in_the_world_stage(self) -> None:
        """段階に入ってから 6 tick の条件は、入った直後は偽で、待ち終えたとみなすと真。"""
        condition = TicksInWorldStageAtLeastCondition(Ticks(6), NoText())
        a_world = world_in_memory(
            world=WORLD,
            world_stage=WorldStage.from_initial_stage(WORLD, _DAY, WorldTick(0)),
            stage_declarations=(_DAY, _NIGHT),
        )

        assert not condition.holds(a_world.facts(), _BY_ALICE)
        assert condition.holds(a_world.facts().as_if_waits_were_over(), _BY_ALICE)

    def test_age_of_an_item(self) -> None:
        """世界に出て 2 tick の松明の、30 tick 以上の条件は偽で、待ち終えたとみなすと真。"""
        a_world, torch = _world_with_torch_from(1)
        condition = ItemAgeAtLeastCondition(item=ThisItem(), ticks=Ticks(30), failure_text=NoText())
        using_torch = ActionAttemptForTests(actor_id=ALICE, item=torch)

        assert not condition.holds(a_world.facts(), using_torch)
        assert condition.holds(a_world.facts().as_if_waits_were_over(), using_torch)

    def test_now_does_not_move(self) -> None:
        """待ち終えたとみなしても、いまの tick は進まない。時刻や、周期で決まる条件は変わらない。"""
        facts = world().facts().as_if_waits_were_over()

        assert facts.now() == WorldTick(0)
        assert not TickModuloCondition(Ticks(2), Ticks(1), NoText()).holds(facts, _BY_ALICE)


def _leaf_conditions() -> list[type[LeafCondition]]:
    return [kind for kind in LeafCondition.__subclasses__() if kind.__module__.startswith("ai_rpg_world.")]


@pytest.mark.parametrize("kind", _leaf_conditions(), ids=lambda kind: kind.__name__)
def test_condition_declaring_a_length_of_time_asks_how_long_to_wait(kind: type[LeafCondition]) -> None:
    """tick の長さ (Ticks、WorldTick) を宣言に持つ条件は、直に比べずに WorldFacts.ticks_to_wait に尋ねる。尋ねない条件を足すと、待てばできる操作が「まだできない」と付かずに黙って消える。周期で決まる TickModuloCondition だけは待っても続けて真にならないので除く。"""
    declares_ticks = any(field.type in ("Ticks", "WorldTick") for field in fields(kind))  # type: ignore[arg-type]

    assert ("ticks_to_wait" in inspect.getsource(kind)) == (declares_ticks and kind is not TickModuloCondition)
