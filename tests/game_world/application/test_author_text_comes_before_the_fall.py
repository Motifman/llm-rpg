"""作者の出来事の効果で人が倒れたとき、そばで見ていた人に、作者の文と倒れた文が両方、作者の文を先にして届くことを、確定したイベントを届ける配線の上で保証する (#2553)。"""

from __future__ import annotations

from ai_rpg_world.game_world.application.settle_world_conditions import (
    SettleWorldConditions,
    SettleWorldConditionsCommand,
)
from ai_rpg_world.game_world.domain.action.action_arguments import ChosenArguments
from ai_rpg_world.game_world.domain.action.interaction_attempts import ObjectInteractionAttempt
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.condition.subject import NamedPerson
from ai_rpg_world.game_world.domain.declaration.object_and_item import ObjectDeclaration
from ai_rpg_world.game_world.domain.declaration.verb import HappeningDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.happening_notice import SightAt
from ai_rpg_world.game_world.domain.effect.body_effects import DamageEffect
from ai_rpg_world.game_world.domain.effect.combined_effects import SequenceEffect
from ai_rpg_world.game_world.domain.effect.effect import Effect
from ai_rpg_world.game_world.domain.perception import Notable
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from tests.game_world.support.people_falling_world import HARU, NATSU, SAYO, WorldOfEightPeople
from tests.game_world.support.verb_declarations_for_tests import seen_clearly_only
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_design_for_tests import character, spot

_FELL = "{actor}が倒れ、動かなくなった。"
_CEILING_FELL = "天井が崩れ落ちた。"


def _knocks_down(*people: PersonId) -> Effect:
    return SequenceEffect(
        tuple(DamageEffect(who=NamedPerson(character(p.value, "square")), amount=Damage(999)) for p in people)
    )


def _seen_in_the_square(text: str) -> SightAt:
    return SightAt(spot=spot("square"), texts=seen_clearly_only(text), salience=Notable())


def _ceiling_falls_on(*people: PersonId) -> HappeningDeclaration:
    return HappeningDeclaration(
        happening_id=HappeningId("ceiling"),
        condition=AlwaysHolds(),
        effect=_knocks_down(*people),
        once=True,
        notice=_seen_in_the_square(_CEILING_FELL),
    )


def _settles(world: WorldOfEightPeople) -> None:
    SettleWorldConditions(world.scope, world.design)(SettleWorldConditionsCommand(SettlingOccasion.AFTER_COMMAND))


class TestAuthorTextAndFallBothReach:
    """作者の文が倒れた文に押し出されず、先に届くことを保証する。"""

    def test_happening_fired_after_a_command(self) -> None:
        """行為のあとの落ち着かせで天井が崩れてサヨが倒れると、ハルには「天井が崩れ落ちた。」、サヨが倒れた文の順で両方届く。"""
        world = WorldOfEightPeople(happenings=[_ceiling_falls_on(SAYO)])

        _settles(world)

        assert world.observations.templates_of(HARU) == [_CEILING_FELL, _FELL]

    def test_happening_fired_as_time_passes(self) -> None:
        """時計が進む確定で天井が崩れてサヨが倒れるときも、落ち着かせは時の経過と別に配られるので、「天井が崩れ落ちた。」、サヨが倒れた文の順で両方届く。"""
        world = WorldOfEightPeople(happenings=[_ceiling_falls_on(SAYO)])

        world.passes_ticks(1)

        assert world.observations.templates_of(HARU) == [_CEILING_FELL, _FELL]

    def test_everyone_knocked_down_is_told(self) -> None:
        """天井が崩れてサヨとナツが倒れると、ハルには「天井が崩れ落ちた。」のあとに、2 人の倒れた文が効果に書いた順でどちらも届く。"""
        world = WorldOfEightPeople(happenings=[_ceiling_falls_on(SAYO, NATSU)])

        _settles(world)

        bodies = world.observations.bodies_of(HARU)
        assert [body.template for body in bodies] == [_CEILING_FELL, _FELL, _FELL]
        assert [body.people["actor"].appearance for body in bodies[1:]] == ["sayo の見た目", "natsu の見た目"]
