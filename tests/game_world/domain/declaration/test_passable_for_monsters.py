"""WorldDesign.passable_for_monsters が、通る条件のある通路のうち獣が通れるものを決めることを、広場 (plaza) から伸びる通路 1 本ずつの世界で保証する。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import cast, final

from ai_rpg_world.game_world.domain.action.trigger import Trigger
from ai_rpg_world.game_world.domain.condition.condition import AwaitsArguments, FailureReason, HiddenFailure
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.passage_traversal_declaration import (
    PassageTraversalDeclaration,
)
from ai_rpg_world.game_world.domain.value_object import PassageId, WorldTick
from tests.game_world.support.world_design_for_tests import compose_world, nouns, passage, spot


@final
@dataclass(frozen=True)
class _Condition:
    answer: bool
    needs: Requirements

    def holds(self, facts: WorldFacts, trigger: Trigger) -> bool:
        return self.answer

    def requirements(self) -> Requirements:
        return self.needs

    def failure_reason_before_arguments(
        self, facts: WorldFacts, trigger: Trigger
    ) -> FailureReason | HiddenFailure | AwaitsArguments | None:
        return None

    def failure_reason(self, facts: WorldFacts, trigger: Trigger) -> FailureReason | HiddenFailure | None:
        return None

    def explains_failure(self) -> bool:
        return True


@final
class _AllOpen:
    def is_traversable(self, passage: PassageDeclaration) -> bool:
        return True


@final
class _Facts:
    def passages(self) -> _AllOpen:
        return _AllOpen()

    def now(self) -> WorldTick:
        return WorldTick(3)


def _passable_when(condition: _Condition) -> bool:
    lane = passage("lane", ("plaza", "well"))
    design = compose_world(
        nouns(spots=(spot("plaza"), spot("well")), passages=(lane,)),
        passage_traversals=(PassageTraversalDeclaration(passage=lane, condition=condition),),
    )
    return PassageId("lane") in design.passable_for_monsters(cast(WorldFacts, _Facts()))


class TestPassableForMonsters:
    """通る条件の付いた通路を、獣が通れるかどうかを保証する。"""

    def test_condition_reading_only_the_world_lets_the_beast_through_while_it_holds(self) -> None:
        """人を読まない条件 (夜だけ通れる、など) が成り立てば通れ、成り立たなければ通れない。"""
        world_only = Requirements.nothing()

        assert (
            _passable_when(_Condition(True, world_only)),
            _passable_when(_Condition(False, world_only)),
        ) == (True, False)

    def test_condition_reading_a_person_keeps_the_beast_out_even_if_it_holds(self) -> None:
        """行う人を読む条件 (荷・鍵・体) は、成り立つと答えても獣は通れない。人だけが通れる抜け道になる。"""
        reads_actor = replace(Requirements.nothing(), subjects=frozenset({SubjectKind.ACTOR}))

        assert _passable_when(_Condition(True, reads_actor)) is False

    def test_condition_drawing_a_chance_keeps_the_beast_out(self) -> None:
        """くじを引く条件は、成り立つと答えても獣は通れない。獣が道を探すたびにくじを引かないように。"""
        draws = replace(Requirements.nothing(), uses_chance=True)

        assert _passable_when(_Condition(True, draws)) is False
