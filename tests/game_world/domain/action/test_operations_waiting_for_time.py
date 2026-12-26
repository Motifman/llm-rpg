"""足りないのが、何かが起きてからの時間だけの行為が「まだできない」(NotYet) として一覧に残り、ほかの理由でできない行為とは分かれることを保証する (#2702)。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_arguments import ChosenArguments
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_prerequisite_check import ActionPrerequisiteCheck
from ai_rpg_world.game_world.domain.action.available_actions import (
    AvailableAction,
    Doable,
    HiddenAction,
    NotNow,
    NotYet,
)
from ai_rpg_world.game_world.domain.action.interaction_attempts import ObjectInteractionAttempt
from ai_rpg_world.game_world.domain.condition.condition import Condition, FailureReason, HiddenFailure, NoText
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition, AnyOfCondition, NotCondition
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.condition.world_time_conditions import TickAtLeastCondition, TickModuloCondition
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import InteractionId, Ticks, WorldTick
from tests.game_world.domain.action.test_action_prerequisite_check import ALICE, LEVER, TEXTS, _world
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.declarations_for_tests import InteractionForTests
from tests.game_world.support.world_design_for_tests import action_texts

_WAITS = TickAtLeastCondition(WorldTick(3), TextWithUnassignedPeople("まだ間があった。"))
_TIME_CANNOT_HELP = TickModuloCondition(Ticks(2), Ticks(1), TextWithUnassignedPeople("巡り合わせが悪かった。"))


class _Declared:
    """操作の前提の代わりに、渡した条件を確かめる。"""

    def __init__(self, condition: Condition) -> None:
        self._condition = condition

    def unmet_precondition(self, attempt: ActionAttempt, facts: WorldFacts) -> FailureReason | HiddenFailure | None:
        return self._condition.failure_reason(facts, attempt)


class _HiddenOnceTimePasses:
    """時間が足りないうちは理由つきで、時間が過ぎれば伏せた理由で欠ける前提。"""

    def unmet_precondition(self, attempt: ActionAttempt, facts: WorldFacts) -> FailureReason | HiddenFailure | None:
        unmet = _WAITS.failure_reason(facts, attempt)
        return HiddenFailure(ConditionPath.root()) if unmet is None else unmet


def _within_reach() -> WorldSession:
    return _world(sections=())


def _pull(*, hidden_while_unmet: bool) -> ObjectInteractionAttempt:
    pull = InteractionForTests(InteractionId("pull"), hidden_while_unmet=hidden_while_unmet)
    return ObjectInteractionAttempt(ALICE, LEVER, pull, ChosenArguments())


def _offered(
    precondition: _Declared | _HiddenOnceTimePasses, *, hidden_while_unmet: bool, world: WorldSession | None = None
) -> tuple[AvailableAction | HiddenAction, ...]:
    facts = (world or _within_reach()).facts()
    return ActionPrerequisiteCheck(action_texts()).offered(
        _pull(hidden_while_unmet=hidden_while_unmet), precondition, facts, TEXTS
    )


def _all(*children: Condition) -> _Declared:
    return _Declared(AllOfCondition(children, NoText()))


_EITHER = pytest.mark.parametrize("hidden_while_unmet", [True, False], ids=["hidden_while_unmet", "always_listed"])


class TestOnlyTimeIsMissing:
    """ほかの条件をすべて満たしていて時間だけが足りない操作は、伏せる印の有る無しによらず NotYet で残ることを保証する。"""

    @_EITHER
    def test_operation_short_of_time_is_listed_as_not_yet(self, hidden_while_unmet: bool) -> None:
        """tick 3 からの操作は、tick 0 では NotYet で並ぶ。"""
        [offered] = _offered(_all(_WAITS), hidden_while_unmet=hidden_while_unmet)

        assert isinstance(offered, AvailableAction) and offered.standing == NotYet()

    @_EITHER
    def test_time_inside_any_of_is_enough(self, hidden_while_unmet: bool) -> None:
        """「巡り合わせが良いか、tick 3 を過ぎたか」のどちらかでよい操作は、待てばできるので NotYet で並ぶ。"""
        either = _Declared(AnyOfCondition((_TIME_CANNOT_HELP, _WAITS), TextWithUnassignedPeople("まだだった。")))

        [offered] = _offered(either, hidden_while_unmet=hidden_while_unmet)

        assert isinstance(offered, AvailableAction) and offered.standing == NotYet()

    def test_operation_with_enough_time_is_doable(self) -> None:
        """tick 3 になると、同じ操作は NotYet ではなく Doable になる。"""
        world = _within_reach()
        while world.clock().now() < WorldTick(3):
            world.clock().advance(world.facts().day_night())

        [offered] = _offered(_all(_WAITS), hidden_while_unmet=True, world=world)

        assert isinstance(offered, AvailableAction) and offered.standing == Doable()

    @_EITHER
    def test_reason_to_be_kept_from_the_actor_does_not_change_the_standing(self, hidden_while_unmet: bool) -> None:
        """時間が過ぎても伏せた理由で断られる操作も NotYet で並ぶ。並ばなければ、伏せた所属が印の有る無しから分かってしまう。"""
        [offered] = _offered(_HiddenOnceTimePasses(), hidden_while_unmet=hidden_while_unmet)

        assert isinstance(offered, AvailableAction) and offered.standing == NotYet()


class TestSomethingElseIsMissing:
    """時間のほかにも足りないものがある操作は、今までどおり伏せるか、理由を持つ NotNow になることを保証する。"""

    @pytest.mark.parametrize(
        "children",
        [(_WAITS, _TIME_CANNOT_HELP), (_TIME_CANNOT_HELP, _WAITS), (_TIME_CANNOT_HELP,)],
        ids=["time_first", "time_last", "no_time"],
    )
    def test_other_missing_condition_keeps_the_old_way(self, children: tuple[Condition, ...]) -> None:
        """待っても満たされない条件が欠けていれば、書いた順によらず、伏せる操作は HiddenAction、伏せない操作は NotNow になる。"""
        [hidden] = _offered(_all(*children), hidden_while_unmet=True)
        [listed] = _offered(_all(*children), hidden_while_unmet=False)

        assert isinstance(hidden, HiddenAction)
        assert isinstance(listed, AvailableAction) and isinstance(listed.standing, NotNow)

    def test_operation_that_closes_with_time_is_not_marked(self) -> None:
        """「tick 0 を過ぎていない」あいだだけの操作は、待つほどできなくなるので NotYet にしない。"""
        closing = NotCondition(replace(_WAITS, tick=WorldTick(0)), TextWithUnassignedPeople("もう遅かった。"))

        [offered] = _offered(_Declared(closing), hidden_while_unmet=True)

        assert isinstance(offered, HiddenAction)

    def test_busy_actor_sees_no_mark(self) -> None:
        """手が離せない人には、時間だけが足りない伏せる操作は並ばず、伏せない操作は NotYet ではなく手が離せない理由の NotNow になる。"""
        world = _within_reach()
        world.aggregates().vitals(ALICE).start_action(busy_until(WorldTick(5)))

        assert _offered(_all(_WAITS), hidden_while_unmet=True, world=world) == ()
        [listed] = _offered(_all(_WAITS), hidden_while_unmet=False, world=world)
        assert isinstance(listed, AvailableAction) and isinstance(listed.standing, NotNow)
