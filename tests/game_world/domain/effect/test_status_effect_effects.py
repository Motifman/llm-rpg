from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.condition.subject import Target
from ai_rpg_world.game_world.domain.declaration.time_and_weather import NoDayNight
from ai_rpg_world.game_world.domain.effect.body_effects import DamageEffect, KillEffect
from ai_rpg_world.game_world.domain.effect.combined_effects import SequenceEffect
from ai_rpg_world.game_world.domain.effect.status_effect_effects import AddStatusEffectEffect, CureStatusEffectEffect
from ai_rpg_world.game_world.domain.exception.person_exception import PersonNotAliveException
from ai_rpg_world.game_world.domain.person import StatusEffect, StatusEffectMemento
from ai_rpg_world.game_world.domain.value_object import Damage, StatusEffectType, Ticks, WorldTick
from tests.game_world.domain.effect._builders import ALICE, BOB, WORLD, vitals
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.status_effects_for_tests import status_effect_declaration
from tests.game_world.support.world_in_memory import with_everyone_placed, world_in_memory

_BLEEDING = status_effect_declaration("bleeding")
_BOB_TO_ALICE = ActionAttemptForTests(actor_id=BOB, target=ALICE)


class TestAddStatusEffectEffect:
    """AddStatusEffectEffect が、いまから書かれた tick の数だけ続く状態を相手に付けることを保証する。"""

    def test_lasts_the_written_ticks_from_now(self) -> None:
        """tick 3 に 12 tick の出血を Alice に付けると、tick 15 まで続く。した側の Bob には付かない。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )
        for _ in range(3):
            world.clock().advance(NoDayNight())

        AddStatusEffectEffect(Target(), _BLEEDING, Ticks(12)).apply(
            world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE
        )

        assert world.facts().vitals(ALICE).felt_status_effects() == (StatusEffect(_BLEEDING, WorldTick(15)),)
        assert world.facts().vitals(BOB).felt_status_effects() == ()

    def test_wound_stays_on_the_one_felled_by_the_blow_before_it(self) -> None:
        """痛手で倒れた相手に続けて出血を付けても断られず、倒れた体に出血が残る。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )
        blow = SequenceEffect(
            (DamageEffect(Target(), Damage(999)), AddStatusEffectEffect(Target(), _BLEEDING, Ticks(12)))
        )

        blow.apply(world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE)

        alice = world.aggregates().vitals(ALICE)
        assert alice.is_down()
        assert alice.memento().status_effects == {StatusEffectMemento(StatusEffectType("bleeding"), WorldTick(12))}

    @pytest.mark.parametrize(
        "deadly",
        [(KillEffect(Target()),), (DamageEffect(Target(), Damage(999)), KillEffect(Target()))],
        ids=["killed", "felled_then_killed"],
    )
    def test_skipped_for_the_one_who_died_midway(self, deadly: tuple[DamageEffect | KillEffect, ...]) -> None:
        """同じ効果の途中で死んだ相手に続けて出血を付けても断られず、相手は死んだまま、出血は付かない。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )

        SequenceEffect((*deadly, AddStatusEffectEffect(Target(), _BLEEDING, Ticks(12)))).apply(
            world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE
        )

        alice = world.aggregates().vitals(ALICE)
        assert alice.is_dead()
        assert alice.memento().status_effects == frozenset()

    def test_refused_for_the_one_dead_before_the_effect(self) -> None:
        """前の効果で死んでいた相手に出血を付けると PersonNotAliveException で断られる。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )
        KillEffect(Target()).apply(world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE)

        with pytest.raises(PersonNotAliveException):
            AddStatusEffectEffect(Target(), _BLEEDING, Ticks(12)).apply(
                world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE
            )


class TestCureStatusEffectEffect:
    """CureStatusEffectEffect が、相手の 1 種類の状態を終わらせることを保証する。"""

    def test_ends_it_on_the_target_only(self) -> None:
        """Alice と Bob の両方が出血しているとき、Alice の出血を治すと、した側の Bob の出血は残る。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )
        for person in (ALICE, BOB):
            world.aggregates().vitals(person).add_status_effect(StatusEffect(_BLEEDING, WorldTick(9)))

        CureStatusEffectEffect(Target(), _BLEEDING).apply(
            world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE
        )

        bleeding = StatusEffectType("bleeding")
        assert not world.facts().vitals(ALICE).has_status_effect(bleeding)
        assert world.facts().vitals(BOB).has_status_effect(bleeding)

    def test_skipped_for_the_one_who_died_midway(self) -> None:
        """同じ効果の途中で死んだ相手の出血を続けて治しても断られず、相手は死んだまま。"""
        world = with_everyone_placed(
            world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(vitals(ALICE), vitals(BOB)))
        )

        SequenceEffect((KillEffect(Target()), CureStatusEffectEffect(Target(), _BLEEDING))).apply(
            world.facts(), world.aggregates().for_one_effect(), _BOB_TO_ALICE
        )

        assert world.aggregates().vitals(ALICE).is_dead()
