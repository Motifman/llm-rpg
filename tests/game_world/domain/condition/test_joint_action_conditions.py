from __future__ import annotations

from ai_rpg_world.game_world.domain.action.trigger import EachPersonOf, JointActionTimedOut
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.joint_action_conditions import TookPartInJointActionCondition
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.subject import EachPerson, SubjectKind
from ai_rpg_world.game_world.domain.value_object.joint_action_id import JointActionId
from tests.game_world.domain.condition._builders import ALICE, BOB, CAROL, world
from tests.game_world.support.declarations_for_tests import JointActionForTests

_TOOK_PART = TookPartInJointActionCondition(who=EachPerson(), failure_text=NoText())
_ALICE_ALONE_TIMED_OUT = JointActionTimedOut(
    JointActionForTests(JointActionId("two_valves")), took_part=frozenset({ALICE})
)


class TestTookPartInJointAction:
    """TookPartInJointActionCondition が、揃いの行為の決着で部分をした人だけを選び、決着のきっかけを読むと要件に書くことを保証する。"""

    def test_selects_only_the_people_who_did_a_part(self) -> None:
        """alice だけが部分をして時間切れになったとき、alice・bob・carol のいる世界でこの条件で人を選ぶと alice だけになる。"""
        chosen = PeopleSelection(where=_TOOK_PART).select(world().facts(), _ALICE_ALONE_TIMED_OUT)

        assert chosen == frozenset({ALICE})

    def test_requires_who_took_part_and_the_subject(self) -> None:
        """要件は、揃いの行為に手を出した人を読むことと、主語 EACH_PERSON。"""
        requirements = _TOOK_PART.requirements()

        assert (requirements.reads_who_took_part_in_joint_action, requirements.subjects) == (
            True,
            frozenset({SubjectKind.EACH_PERSON}),
        )

    def test_is_false_for_someone_who_did_no_part(self) -> None:
        """alice だけが部分をした時間切れで、その人が bob や carol なら偽。"""
        facts = world().facts()

        assert [
            _TOOK_PART.holds(facts, EachPersonOf(_ALICE_ALONE_TIMED_OUT, person)) for person in (ALICE, BOB, CAROL)
        ] == [True, False, False]
