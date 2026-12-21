from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import HappeningFired
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Actor, NamedPerson, SubjectKind, Target
from ai_rpg_world.game_world.domain.declaration.time_and_weather import NoDayNight
from ai_rpg_world.game_world.domain.effect.body_effects import (
    DamageEffect,
    HealEffect,
    KillEffect,
    RestEffect,
    ReviveEffect,
    SatisfyHungerEffect,
)
from ai_rpg_world.game_world.domain.exception.rules_exception import HungerNotDeclaredException
from ai_rpg_world.game_world.domain.person import (
    Alive,
    Dead,
    Died,
    Down,
    PersonVitals,
    StruckByPerson,
    WorldHappening,
)
from ai_rpg_world.game_world.domain.rules.hunger_rule import NoHunger
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    FatigueAmount,
    HealAmount,
    HitPoints,
    HungerAmount,
    Rate,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson, PersonBody
from ai_rpg_world.game_world.domain.world_consistency import DeadPeopleSettled
from ai_rpg_world.game_world.domain.world_progress import VoteFor
from tests.game_world.domain.effect._builders import ALICE, BOB, WORLD, character, vitals
from tests.game_world.domain.whereabouts._builders import spot
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.declarations_for_tests import HappeningForTests
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import group_decision
from tests.game_world.support.world_in_memory import with_everyone_placed, world_in_memory
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests


def _world(*people_vitals: PersonVitals, ticks: int = 0) -> WorldSession:
    unwritten = tuple(vitals(person) for person in (ALICE, BOB) if person not in {one.person for one in people_vitals})
    world = with_everyone_placed(world_in_memory(world=WORLD, people=(ALICE, BOB), vitals=(*people_vitals, *unwritten)))
    for _ in range(ticks):
        world.clock().advance(NoDayNight())
    return world


_EXILE = group_decision("exile")
_PLAZA = spot("plaza")


def _world_where_the_departed_act(ticks: int = 0) -> WorldSession:
    world = world_in_memory(
        world=WORLD,
        rules=replace(world_rules_for_tests(), departed_persons_act=True),
        people=(ALICE, BOB),
        spots=(_PLAZA,),
        vitals=(vitals(ALICE), vitals(BOB)),
        group_decisions=(_EXILE,),
    )
    for person in (ALICE, BOB):
        world.aggregates().whereabouts().place(PersonBody(person), _PLAZA)
    for _ in range(ticks):
        world.clock().advance(NoDayNight())
    return world


def _bob_kills_alice(world: WorldSession) -> None:
    KillEffect(Target()).apply(
        world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=BOB, target=ALICE)
    )


class TestKillEffect:
    """KillEffect が、相手をその場で死なせ、結末・去った人・投票を同じ操作のうちに死に追いつかせることを保証する。"""

    def test_target_dies_at_once_with_death_as_outcome(self) -> None:
        """tick 3 に Bob が Alice を殺すと、Alice は倒れずに Dead(died_at=3) になり、結末は Died に決まる。"""
        world = _world_where_the_departed_act(ticks=3)

        _bob_kills_alice(world)

        assert (
            world.aggregates().vitals(ALICE).life_state(),
            world.facts().outcomes().outcome_of(ALICE),
        ) == (Dead(died_at=WorldTick(3)), Died())

    def test_killed_person_is_placed_as_departed_beside_the_body(self) -> None:
        """去った人が動く世界で Bob が広場の Alice を殺すと、去った Alice が広場に置かれる。"""
        world = _world_where_the_departed_act()

        _bob_kills_alice(world)

        assert world.facts().whereabouts().spot_of(DepartedPerson(ALICE)) == _PLAZA.spot_id

    def test_killed_person_leaves_an_open_vote_and_ballots_for_her_come_back(self) -> None:
        """開いている投票で Bob が Alice に入れていたとき、Bob が Alice を殺すと、Alice は選ばれる人からも投票する人からも外れ、Bob の票は戻る。"""
        world = _world_where_the_departed_act()
        exile = world.aggregates().group_decision(_EXILE)
        exile.start(frozenset({ALICE, BOB}), frozenset({ALICE, BOB}))
        exile.cast(BOB, VoteFor(ALICE))

        _bob_kills_alice(world)

        assert world.facts().group_decision(_EXILE).involves(ALICE) is False
        assert exile.memento().ballots == frozenset()

    def test_world_is_consistent_about_the_killed_person(self) -> None:
        """Bob が Alice を殺した直後の世界は、死んだ人についての辻褄の検査 (DeadPeopleSettled) に通る。"""
        world = _world_where_the_departed_act()

        _bob_kills_alice(world)

        DeadPeopleSettled.require(world.facts())


class TestDamageEffect:
    """DamageEffect が、傷ついた人の体力を減らし、倒れた理由をきっかけに尋ねることを保証する。"""

    def test_person_struck_by_another_falls_by_that_person(self) -> None:
        """Bob が Alice に体力ぶんの痛手を与えると、Alice は今の tick に倒れ、倒れた理由は StruckByPerson(Bob)。"""
        world = _world(vitals(ALICE, hp=10), ticks=3)
        bob_hits_alice = ActionAttemptForTests(actor_id=BOB, target=ALICE)

        DamageEffect(Target(), Damage(10)).apply(world.facts(), world.aggregates().for_one_effect(), bob_hits_alice)

        assert world.aggregates().vitals(ALICE).memento().life_state == Down(
            fell_at=WorldTick(3), cause=StruckByPerson(BOB)
        )

    def test_person_hurt_by_own_action_falls_by_world_happening(self) -> None:
        """Alice が罠に触れて自分が傷つくと、倒れた理由は WorldHappening()。"""
        world = _world(vitals(ALICE, hp=4))
        alice_touches_trap = ActionAttemptForTests(actor_id=ALICE)

        DamageEffect(Actor(), Damage(4)).apply(world.facts(), world.aggregates().for_one_effect(), alice_touches_trap)

        assert world.aggregates().vitals(ALICE).memento().life_state == Down(
            fell_at=WorldTick(0), cause=WorldHappening()
        )

    def test_person_hurt_by_happening_falls_by_world_happening(self) -> None:
        """出来事が名指しした Alice を傷つけると、倒れた理由は WorldHappening()。"""
        world = _world(vitals(ALICE, hp=4))
        rockfall = HappeningFired(HappeningForTests(HappeningId("rockfall")))

        DamageEffect(NamedPerson(character(ALICE)), Damage(4)).apply(
            world.facts(), world.aggregates().for_one_effect(), rockfall
        )

        assert world.aggregates().vitals(ALICE).memento().life_state == Down(
            fell_at=WorldTick(0), cause=WorldHappening()
        )

    def test_damage_short_of_hit_points_only_lowers_them(self) -> None:
        """体力 10 の Alice に 3 の痛手を与えると、体力は 7 になり、起きたまま。"""
        world = _world(vitals(ALICE, hp=10))

        DamageEffect(Target(), Damage(3)).apply(
            world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=BOB, target=ALICE)
        )

        assert world.aggregates().vitals(ALICE).hp() == HitPoints(current=7, maximum=10)
        assert world.aggregates().vitals(ALICE).memento().life_state == Alive()

    def test_requires_only_its_subject(self) -> None:
        """要るものは、傷つける人の主語 (Target) だけ。"""
        assert DamageEffect(Target(), Damage(1)).requirements() == Requirements(
            subjects=frozenset({SubjectKind.TARGET}),
            uses_chance=False,
            uses_action_arguments=frozenset(),
            waits_for_flags=frozenset(),
            reads_world_stage=False,
            reads_day_phases=frozenset(),
            reads_weather=False,
            raises_flags=frozenset(),
            closes_group_decisions=frozenset(),
            may_hide_membership=False,
            reads_happenings=frozenset(),
        )


class TestHealAndReviveEffect:
    """HealEffect と ReviveEffect が、その人の体力を戻すことを保証する。"""

    def test_heal_raises_hit_points(self) -> None:
        """体力 4 の Alice を 3 癒すと、体力は 7 になる。"""
        world = _world(vitals(ALICE, hp=4))

        HealEffect(Actor(), HealAmount(3)).apply(
            world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=ALICE)
        )

        assert world.aggregates().vitals(ALICE).hp() == HitPoints(current=7, maximum=10)

    def test_revive_wakes_fallen_person_with_rate_of_maximum(self) -> None:
        """倒れた Alice (最大体力 10) を率 0.5 で起こすと、体力 5 で起きている。"""
        world = _world(vitals(ALICE, hp=1))
        world.aggregates().vitals(ALICE).take_damage(Damage(1), WorldTick(0), WorldHappening(), happened=UNWATCHED)

        ReviveEffect(Target(), Rate(0.5)).apply(
            world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=BOB, target=ALICE)
        )

        assert world.aggregates().vitals(ALICE).memento().life_state == Alive()
        assert world.aggregates().vitals(ALICE).hp() == HitPoints(current=5, maximum=10)


class TestSatisfyHungerAndRestEffect:
    """SatisfyHungerEffect と RestEffect が、世界の規則で空腹と疲れを減らすことを保証する。"""

    def test_satisfy_hunger_lowers_hunger(self) -> None:
        """空腹 3 の Alice が 2 満たすと、空腹は 1 になる。"""
        world = _world(vitals(ALICE))
        rules = world.facts().rules()
        for tick in range(3):
            world.aggregates().vitals(ALICE).pass_time(
                WorldTick(tick), rules.death, rules.hunger, rules.fatigue, travelled=False, happened=UNWATCHED
            )

        SatisfyHungerEffect(Actor(), HungerAmount(2)).apply(
            world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=ALICE)
        )

        assert world.aggregates().vitals(ALICE).hunger() == HungerAmount(1)

    def test_feeding_in_a_world_without_hunger_raises(self) -> None:
        """空腹の無い世界で食べさせる効果が届くと、黙って何もしないのではなく HungerNotDeclaredException を投げる。"""
        world = world_in_memory(
            world=WORLD,
            rules=replace(world_rules_for_tests(), hunger=NoHunger()),
            people=(ALICE,),
            vitals=(vitals(ALICE),),
        )

        with pytest.raises(HungerNotDeclaredException):
            SatisfyHungerEffect(Actor(), HungerAmount(2)).apply(
                world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=ALICE)
            )

    def test_rest_lowers_fatigue(self) -> None:
        """疲れ 4 の Alice が 3 休むと、疲れは 1 になる。"""
        world = _world(vitals(ALICE))
        rules = world.facts().rules()
        world.aggregates().vitals(ALICE).exert(rules.fatigue)
        world.aggregates().vitals(ALICE).exert(rules.fatigue)

        RestEffect(Actor(), FatigueAmount(3)).apply(
            world.facts(), world.aggregates().for_one_effect(), ActionAttemptForTests(actor_id=ALICE)
        )

        assert world.aggregates().vitals(ALICE).fatigue() == FatigueAmount(1)
