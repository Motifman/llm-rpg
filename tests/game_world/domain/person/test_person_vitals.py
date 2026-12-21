from __future__ import annotations

from collections.abc import Callable

import pytest

from ai_rpg_world.game_world.domain.action.action_attempt import DoesNotUseBody, UsesBody
from ai_rpg_world.game_world.domain.exception.action_exception import UndeclaredNounException
from ai_rpg_world.game_world.domain.exception.game_world_exception import (
    GameWorldDomainException,
)
from ai_rpg_world.game_world.domain.exception.person_exception import (
    HitPointsDoNotMatchLifeStateException,
    PersonAlreadyDeadException,
    PersonNotAliveException,
    PersonNotDownException,
    PersonStartsFallenException,
    StatusEffectKindRepeatedException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import DeadPerceiver, DepartedPerceiver, LivingPerceiver
from ai_rpg_world.game_world.domain.person import (
    Alive,
    BodyChange,
    Busy,
    Dead,
    DiedAfterFalling,
    DiedOnTheSpot,
    Down,
    FatigueLevelChangedEvent,
    HungerLevelChangedEvent,
    NoPreviousAction,
    NoPreviousStatusEffect,
    NotBusy,
    NothingShownYet,
    PersonBecameBusyEvent,
    PersonBodyShownEvent,
    PersonDamagedEvent,
    PersonDiedEvent,
    PersonFellEvent,
    PersonHealedEvent,
    PersonRevivedEvent,
    PersonVitals,
    PersonVitalsMemento,
    ShownBody,
    Starvation,
    StatusEffectAddedEvent,
    StatusEffectEndedEvent,
    StatusEffectMemento,
    StruckByPerson,
    SufferedStatusEffect,
    WorldHappening,
)
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.rules.fatigue_rule import FatigueLevel, FatigueLevelName, FatigueRule
from ai_rpg_world.game_world.domain.rules.hunger_rule import (
    HungerLevel,
    HungerLevelName,
    HungerRule,
    NoHunger,
    NoStarvationDamage,
)
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    FatigueAmount,
    HealAmount,
    HitPoints,
    HungerAmount,
    PersonId,
    Rate,
    SpotId,
    StatusEffectType,
    Ticks,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import (
    FreeToAct,
    InTheMiddleOfAction,
    TravellingBetweenSpots,
    UnableToAct,
)
from ai_rpg_world.game_world.domain.whereabouts import AtSpot, DepartedPerson, OpenArea, PersonBody
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.memento_for_tests import rebuilt_from_memento
from tests.game_world.support.status_effects_for_tests import status_effect, status_effect_declaration
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import character, compose_world, nouns, spot

_ALICE = PersonId("alice")
_BOB = PersonId("bob")
_STRUCK = StruckByPerson(_BOB)


def _vitals(current: int = 10, maximum: int = 10) -> PersonVitals:
    vitals = PersonVitals.start(_ALICE, HitPoints(current=current, maximum=maximum))
    vitals.clear_events()
    return vitals


def _hunger(per_tick: int = 1, limit: int = 3, starvation: int | None = 2) -> HungerRule:
    return HungerRule(
        per_tick=HungerAmount(per_tick),
        limit=HungerAmount(limit),
        starvation_damage=NoStarvationDamage() if starvation is None else Damage(starvation),
        levels=(
            HungerLevel(starts_at=HungerAmount(0), name=HungerLevelName("満腹")),
            HungerLevel(starts_at=HungerAmount(2), name=HungerLevelName("空腹")),
        ),
    )


def _hunger_that_does_not_grow() -> HungerRule:
    return _hunger(per_tick=0)


def _fatigue(per_exertion: int = 2, limit: int = 4, recovery: int = 1) -> FatigueRule:
    return FatigueRule(
        per_exertion=FatigueAmount(per_exertion),
        recovery_per_tick=FatigueAmount(recovery),
        limit=FatigueAmount(limit),
        levels=(
            FatigueLevel(starts_at=FatigueAmount(0), name=FatigueLevelName("元気")),
            FatigueLevel(starts_at=FatigueAmount(3), name=FatigueLevelName("疲れた")),
        ),
    )


def _death(grace: int = 2) -> DeathRule:
    return DeathRule(grace=Ticks(grace))


def _fallen(at: int = 5) -> PersonVitals:
    vitals = _vitals()
    vitals.take_damage(Damage(10), WorldTick(at), _STRUCK, happened=UNWATCHED)
    vitals.clear_events()
    return vitals


def _dead() -> PersonVitals:
    vitals = _fallen(at=5)
    vitals.pass_time(
        WorldTick(7), _death(grace=2), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
    )
    vitals.clear_events()
    return vitals


class TestStart:
    """PersonVitals.start が、受け取った HP で起きている人の体を作ることを保証する。"""

    def test_starts_alive_with_the_given_hit_points(self) -> None:
        """渡した HitPoints を持ち、Alive で始まり、行為ができる。"""
        vitals = PersonVitals.start(_ALICE, HitPoints(current=7, maximum=10))

        assert vitals.hp() == HitPoints(current=7, maximum=10)
        assert vitals.memento().life_state == Alive()
        assert vitals.can_act()

    def test_starts_without_events(self) -> None:
        """作っただけではドメインイベントをためない。"""
        vitals = PersonVitals.start(_ALICE, HitPoints(current=10, maximum=10))

        assert vitals.get_events() == []

    def test_keeps_the_person_as_its_id(self) -> None:
        """人ごとの集約として、自分の PersonId を持つ。"""
        assert PersonVitals.start(_ALICE, HitPoints(current=10, maximum=10)).person == _ALICE

    def test_zero_hit_points_raises_domain_exception(self) -> None:
        """今の HP が 0 の体は、起きている人として始められないので PersonStartsFallenException を投げる。"""
        with pytest.raises(PersonStartsFallenException):
            PersonVitals.start(_ALICE, HitPoints(current=0, maximum=10))


class TestTakeDamage:
    """take_damage が HP を減らし、0 になったら Down にすることを保証する。"""

    def test_damage_lowers_hit_points_and_reports_before_and_after(self) -> None:
        """HP 10 の人に 3 の痛手を与えると HP 7 になり、前後の HP と原因を持つ PersonDamagedEvent を 1 件ためる。"""
        vitals = _vitals()

        vitals.take_damage(Damage(3), WorldTick(5), _STRUCK, happened=UNWATCHED)

        assert vitals.hp() == HitPoints(current=7, maximum=10)
        assert vitals.memento().life_state == Alive()
        [event] = vitals.get_events()
        assert isinstance(event, PersonDamagedEvent)
        assert (event.person, event.amount, event.hp_before, event.hp_after, event.cause) == (
            _ALICE,
            Damage(3),
            HitPoints(current=10, maximum=10),
            HitPoints(current=7, maximum=10),
            _STRUCK,
        )

    def test_hit_points_reaching_zero_makes_the_person_fall(self) -> None:
        """HP が 0 になると Down(fell_at=now, cause) になり、PersonDamagedEvent のあとに PersonFellEvent をためる。"""
        vitals = _vitals()

        vitals.take_damage(Damage(12), WorldTick(5), WorldHappening(), happened=UNWATCHED)

        assert vitals.hp() == HitPoints(current=0, maximum=10)
        assert vitals.memento().life_state == Down(fell_at=WorldTick(5), cause=WorldHappening())
        assert not vitals.can_act()
        damaged, fell = vitals.get_events()
        assert isinstance(damaged, PersonDamagedEvent)
        assert isinstance(fell, PersonFellEvent)
        assert (fell.person, fell.fell_at, fell.cause) == (_ALICE, WorldTick(5), WorldHappening())

    def test_damage_to_a_fallen_person_raises_domain_exception_without_events(self) -> None:
        """Down の人への痛手は PersonNotAliveException を投げ、イベントをためない。"""
        vitals = _fallen()

        with pytest.raises(PersonNotAliveException):
            vitals.take_damage(Damage(1), WorldTick(6), _STRUCK, happened=UNWATCHED)
        assert vitals.get_events() == []

    def test_damage_to_a_dead_person_raises_domain_exception(self) -> None:
        """Dead の人への痛手は PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            _dead().take_damage(Damage(1), WorldTick(9), _STRUCK, happened=UNWATCHED)


class TestDieWhereFallen:
    """die_where_fallen が、倒れている人だけをその場で死なせることを保証する (#2604)。"""

    def test_fallen_person_dies_on_the_spot(self) -> None:
        """tick 5 に倒れた人は、tick 6 に Dead(died_at=6) になり、死に方が DiedOnTheSpot の PersonDiedEvent を 1 件ためる。"""
        vitals = _fallen(at=5)

        vitals.die_where_fallen(WorldTick(6), happened=UNWATCHED)

        assert vitals.memento().life_state == Dead(died_at=WorldTick(6))
        [event] = vitals.get_events()
        assert isinstance(event, PersonDiedEvent)
        assert (event.died_at, event.how) == (WorldTick(6), DiedOnTheSpot())

    @pytest.mark.parametrize("body", [_vitals(), _dead()], ids=["alive", "dead"])
    def test_person_who_is_not_down_raises_domain_exception(self, body: PersonVitals) -> None:
        """起きている人と死んだ人には PersonNotDownException を投げ、イベントをためない。"""
        with pytest.raises(PersonNotDownException):
            body.die_where_fallen(WorldTick(9), happened=UNWATCHED)
        assert body.get_events() == []


class TestHeal:
    """heal が起きている人の HP を最大値まで戻すことを保証する。"""

    def test_heal_raises_hit_points_and_reports_before_and_after(self) -> None:
        """HP 4/10 の人を 3 回復すると 7 になり、前後の HP を持つ PersonHealedEvent をためる。"""
        vitals = _vitals(current=4)

        vitals.heal(HealAmount(3))

        assert vitals.hp() == HitPoints(current=7, maximum=10)
        [event] = vitals.get_events()
        assert isinstance(event, PersonHealedEvent)
        assert (event.person, event.hp_before, event.hp_after) == (
            _ALICE,
            HitPoints(current=4, maximum=10),
            HitPoints(current=7, maximum=10),
        )

    def test_heal_stops_at_maximum(self) -> None:
        """回復は最大値で止まる。"""
        vitals = _vitals(current=9)

        vitals.heal(HealAmount(5))

        assert vitals.hp() == HitPoints(current=10, maximum=10)

    def test_heal_at_full_hit_points_changes_nothing_and_raises_no_event(self) -> None:
        """HP が満タンの人を回復しても HP は変わらず、状態が変わらないのでイベントをためない。"""
        vitals = _vitals()

        vitals.heal(HealAmount(5))

        assert vitals.get_events() == []

    @pytest.mark.parametrize("make", [_fallen, _dead])
    def test_heal_on_a_person_not_alive_raises_domain_exception(self, make) -> None:
        """Down・Dead の人の回復は PersonNotAliveException を投げる (起こすのは revive)。"""
        with pytest.raises(PersonNotAliveException):
            make().heal(HealAmount(1))


class TestRevive:
    """revive が倒れた人だけを、最大 HP に率を掛けた HP で起こすことを保証する。"""

    def test_revive_wakes_a_fallen_person_with_rounded_down_hit_points(self) -> None:
        """最大 7 の倒れた人を率 0.6 で起こすと、4.2 を切り捨てた HP 4 で Alive になり、PersonRevivedEvent をためる。"""
        vitals = PersonVitals.start(_ALICE, HitPoints(current=7, maximum=7))
        vitals.take_damage(Damage(7), WorldTick(5), _STRUCK, happened=UNWATCHED)
        vitals.clear_events()

        vitals.revive(Rate(0.6), WorldTick(6))

        assert vitals.hp() == HitPoints(current=4, maximum=7)
        assert vitals.memento().life_state == Alive()
        [event] = vitals.get_events()
        assert isinstance(event, PersonRevivedEvent)
        assert (event.person, event.revived_at, event.hp_after) == (_ALICE, WorldTick(6), HitPoints(4, 7))

    @pytest.mark.parametrize(("rate", "expected"), [(0.29, 29), (0.57, 57)])
    def test_revive_rounds_down_the_exact_product(self, rate: float, expected: int) -> None:
        """最大 100 を率 0.29 / 0.57 で起こすと、浮動小数の誤差で 1 減らさず、29 / 57 で起きる。"""
        vitals = PersonVitals.start(_ALICE, HitPoints(current=100, maximum=100))
        vitals.take_damage(Damage(100), WorldTick(5), _STRUCK, happened=UNWATCHED)

        vitals.revive(Rate(rate), WorldTick(6))

        assert vitals.hp() == HitPoints(current=expected, maximum=100)

    def test_revive_with_zero_rate_still_wakes_with_one_hit_point(self) -> None:
        """率が 0 でも、起きたのに HP 0 にはならず HP 1 で起きる。"""
        vitals = _fallen()

        vitals.revive(Rate(0.0), WorldTick(6))

        assert vitals.hp() == HitPoints(current=1, maximum=10)

    def test_revive_on_an_alive_person_raises_domain_exception(self) -> None:
        """起きている人の revive は PersonNotDownException を投げ、イベントをためない。"""
        vitals = _vitals()

        with pytest.raises(PersonNotDownException):
            vitals.revive(Rate(0.6), WorldTick(6))
        assert vitals.get_events() == []

    def test_revive_on_a_dead_person_raises_domain_exception(self) -> None:
        """死んだ人の revive は PersonAlreadyDeadException を投げ、死んだままでイベントをためない。"""
        vitals = _dead()

        with pytest.raises(PersonAlreadyDeadException):
            vitals.revive(Rate(0.6), WorldTick(9))
        assert vitals.is_dead()
        assert vitals.get_events() == []


class TestPassTimeDeath:
    """pass_time が、倒れてから DeathRule.grace が過ぎた tick に人を死なせることを保証する。"""

    def test_fallen_person_survives_before_grace_passes(self) -> None:
        """tick 5 に倒れ猶予 2 なら、tick 6 の pass_time ではまだ Down のまま。"""
        vitals = _fallen(at=5)

        vitals.pass_time(WorldTick(6), _death(grace=2), _hunger(), _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.memento().life_state == Down(fell_at=WorldTick(5), cause=_STRUCK)
        assert vitals.get_events() == []

    def test_fallen_person_dies_when_grace_has_passed(self) -> None:
        """tick 5 に倒れ猶予 2 なら、tick 7 の pass_time で Dead(died_at=7) になり PersonDiedEvent をためる。"""
        vitals = _fallen(at=5)

        vitals.pass_time(WorldTick(7), _death(grace=2), _hunger(), _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.memento().life_state == Dead(died_at=WorldTick(7))
        assert vitals.is_dead()
        [event] = vitals.get_events()
        assert isinstance(event, PersonDiedEvent)
        assert (event.person, event.died_at, event.how) == (_ALICE, WorldTick(7), DiedAfterFalling())

    def test_dead_person_changes_nothing_as_time_passes(self) -> None:
        """死んだ人は時が過ぎても何も変わらず、イベントをためない。"""
        vitals = _dead()

        vitals.pass_time(WorldTick(20), _death(), _hunger(), _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.memento().life_state == Dead(died_at=WorldTick(7))
        assert vitals.get_events() == []

    def test_alive_person_is_not_dead(self) -> None:
        """起きている人と倒れた人は is_dead が偽。"""
        assert not _vitals().is_dead()
        assert not _fallen().is_dead()


class TestDieOnTheSpot:
    """die_on_the_spot が、生きている人を倒れる間も無くその場で死なせることを保証する。"""

    def test_living_person_dies_at_once_without_falling(self) -> None:
        """体力 10 のアリスが tick 4 にその場で死ぬと、Dead(died_at=4) と体力 0 になり、その場で死んだ PersonDiedEvent だけをためる (倒れた・傷ついたイベントは出ない)。"""
        vitals = _vitals(current=10)

        vitals.die_on_the_spot(WorldTick(4), happened=UNWATCHED)

        assert (vitals.memento().life_state, vitals.hp()) == (
            Dead(died_at=WorldTick(4)),
            HitPoints(current=0, maximum=10),
        )
        [event] = vitals.get_events()
        assert isinstance(event, PersonDiedEvent)
        assert (event.person, event.died_at, event.how) == (_ALICE, WorldTick(4), DiedOnTheSpot())

    def test_fallen_person_cannot_die_on_the_spot(self) -> None:
        """倒れている人をその場で死なせようとすると PersonNotAliveException で断り、倒れたままでイベントもためない。"""
        vitals = _fallen(at=5)

        with pytest.raises(PersonNotAliveException):
            vitals.die_on_the_spot(WorldTick(6), happened=UNWATCHED)

        assert (vitals.memento().life_state, vitals.get_events()) == (Down(fell_at=WorldTick(5), cause=_STRUCK), [])


class TestIsDown:
    """is_down が、倒れていて死んではいない人だけを真と答えることを保証する。"""

    def test_fallen_person_is_down(self) -> None:
        """HP が 0 になって倒れた人は is_down が真。"""
        assert _fallen().is_down()

    def test_alive_person_is_not_down(self) -> None:
        """起きている人は is_down が偽。"""
        assert not _vitals().is_down()

    def test_dead_person_is_not_down(self) -> None:
        """倒れたまま猶予が過ぎて死んだ人は is_down が偽。"""
        assert not _dead().is_down()


class TestPassTimeHunger:
    """pass_time が起きている人の空腹を進め、限界のあいだ飢えの痛手を与えることを保証する。"""

    def test_hunger_level_change_raises_event_with_before_and_after(self) -> None:
        """空腹が段階の境目 (2) に達した pass_time だけ、前後の段階を持つ HungerLevelChangedEvent をためる。"""
        vitals = _vitals()
        rule = _hunger(per_tick=1)

        vitals.pass_time(WorldTick(1), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        assert vitals.get_events() == []

        vitals.pass_time(WorldTick(2), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)

        [event] = vitals.get_events()
        assert isinstance(event, HungerLevelChangedEvent)
        assert (event.person, event.level_before.name.value, event.level_after.name.value) == (
            _ALICE,
            "満腹",
            "空腹",
        )

    def test_world_without_hunger_neither_grows_hunger_nor_harms(self) -> None:
        """空腹の無い世界 (NoHunger) では、空腹 1 の人が 200 tick 過ごしても空腹は 1 のままで、痛手も段階の知らせも無い。"""
        vitals = _vitals()
        vitals.pass_time(WorldTick(0), _death(), _hunger(per_tick=1), _fatigue(), travelled=False, happened=UNWATCHED)

        for tick in range(1, 201):
            vitals.pass_time(WorldTick(tick), _death(), NoHunger(), _fatigue(), travelled=False, happened=UNWATCHED)

        assert (vitals.hunger(), vitals.hp()) == (HungerAmount(1), HitPoints(current=10, maximum=10))
        assert vitals.get_events() == []

    def test_fallen_person_does_not_grow_hungry(self) -> None:
        """倒れている人の空腹を進めようとすると PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            _fallen().grow_hungry(WorldTick(6), _hunger(), happened=UNWATCHED)

    def test_starving_person_takes_starvation_damage_every_tick(self) -> None:
        """空腹が限界 (3) のあいだ、pass_time ごとに原因 Starvation の痛手 2 を受ける。"""
        vitals = _vitals()
        rule = _hunger(per_tick=1, limit=3, starvation=2)
        for tick in (1, 2):
            vitals.pass_time(WorldTick(tick), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.clear_events()

        vitals.pass_time(WorldTick(3), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.pass_time(WorldTick(4), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.hp() == HitPoints(current=6, maximum=10)
        damaged = [e for e in vitals.get_events() if isinstance(e, PersonDamagedEvent)]
        assert [(e.amount, e.cause) for e in damaged] == [(Damage(2), Starvation()), (Damage(2), Starvation())]

    def test_hunger_stops_at_the_limit_and_raises_no_further_level_event(self) -> None:
        """限界を超えて空腹は増えず、段階が変わらないので限界のあとは HungerLevelChangedEvent を出さない。"""
        vitals = _vitals()
        rule = _hunger(per_tick=5, limit=3, starvation=None)

        vitals.pass_time(WorldTick(1), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.clear_events()
        vitals.pass_time(WorldTick(2), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.get_events() == []

    def test_hunger_beyond_the_limit_is_not_kept(self) -> None:
        """限界 3 を超えて進めても空腹は 3 で止まるので、2 食べると 1 になり満腹の段階に戻る。"""
        vitals = _vitals()
        rule = _hunger(per_tick=5, limit=3, starvation=None)
        for tick in (1, 2, 3):
            vitals.pass_time(WorldTick(tick), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.clear_events()

        vitals.satisfy_hunger(HungerAmount(2), rule)

        [event] = vitals.get_events()
        assert isinstance(event, HungerLevelChangedEvent)
        assert event.level_after.name.value == "満腹"

    def test_no_starvation_damage_means_starving_does_not_hurt(self) -> None:
        """starvation_damage が NoStarvationDamage なら、限界のあいだも HP は減らない。"""
        vitals = _vitals()
        rule = _hunger(per_tick=3, limit=3, starvation=None)

        vitals.pass_time(WorldTick(1), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.pass_time(WorldTick(2), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.hp() == HitPoints(current=10, maximum=10)

    def test_starvation_can_make_the_person_fall(self) -> None:
        """飢えの痛手で HP が 0 になると、原因 Starvation で Down になる。"""
        vitals = _vitals(current=2)

        vitals.pass_time(
            WorldTick(1),
            _death(grace=5),
            _hunger(per_tick=3, limit=3, starvation=2),
            _fatigue(),
            travelled=False,
            happened=UNWATCHED,
        )

        assert vitals.memento().life_state == Down(fell_at=WorldTick(1), cause=Starvation())

    def test_zero_grace_kills_a_person_who_starves_in_the_same_pass(self) -> None:
        """猶予 0 の世界で飢えて倒れた人は、同じ pass_time で Dead になる (倒れたらすぐ死ぬ)。"""
        vitals = _vitals(current=2)

        vitals.pass_time(
            WorldTick(1),
            _death(grace=0),
            _hunger(per_tick=3, limit=3, starvation=2),
            _fatigue(),
            travelled=False,
            happened=UNWATCHED,
        )

        assert vitals.memento().life_state == Dead(died_at=WorldTick(1))
        assert [type(e) for e in vitals.get_events()] == [
            HungerLevelChangedEvent,
            PersonDamagedEvent,
            PersonFellEvent,
            PersonDiedEvent,
        ]

    def test_hunger_does_not_advance_while_fallen(self) -> None:
        """倒れているあいだは空腹が進まないので、起こしたあとも段階は変わっていない。"""
        vitals = _fallen(at=0)
        rule = _hunger(per_tick=1, limit=3)
        for tick in (1, 2, 3):
            vitals.pass_time(WorldTick(tick), _death(grace=10), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.revive(Rate(1.0), WorldTick(4))
        vitals.clear_events()

        vitals.pass_time(WorldTick(5), _death(grace=10), rule, _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.get_events() == []


class TestSatisfyHunger:
    """satisfy_hunger が空腹を減らし、段階が変わったときだけ知らせることを保証する。"""

    def test_eating_lowers_the_hunger_level(self) -> None:
        """空腹の段階の人が食べて満腹の段階に戻ると、HungerLevelChangedEvent をためる。"""
        vitals = _vitals()
        rule = _hunger(per_tick=2, limit=3, starvation=None)
        vitals.pass_time(WorldTick(1), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.clear_events()

        vitals.satisfy_hunger(HungerAmount(5), rule)

        [event] = vitals.get_events()
        assert isinstance(event, HungerLevelChangedEvent)
        assert (event.level_before.name.value, event.level_after.name.value) == ("空腹", "満腹")

    def test_eating_without_level_change_raises_no_event(self) -> None:
        """段階が変わらない食事はイベントをためない。"""
        vitals = _vitals()
        rule = _hunger(per_tick=1)
        vitals.pass_time(WorldTick(1), _death(), rule, _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.clear_events()

        vitals.satisfy_hunger(HungerAmount(1), rule)

        assert vitals.get_events() == []

    @pytest.mark.parametrize("make", [_fallen, _dead])
    def test_eating_while_not_alive_raises_domain_exception(self, make) -> None:
        """Down・Dead の人は食べられず、PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            make().satisfy_hunger(HungerAmount(1), _hunger())


class TestFatigue:
    """exert と rest が疲れを上下させ、段階が変わったときだけ知らせることを保証する。"""

    def test_exertion_crossing_a_level_raises_event(self) -> None:
        """疲れ 0 から 2 ずつ体を使い、境目 3 を越えた 2 回目だけ FatigueLevelChangedEvent をためる。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=2, limit=4)

        vitals.exert(rule)
        assert vitals.get_events() == []
        vitals.exert(rule)

        [event] = vitals.get_events()
        assert isinstance(event, FatigueLevelChangedEvent)
        assert (event.person, event.level_before.name.value, event.level_after.name.value) == (
            _ALICE,
            "元気",
            "疲れた",
        )

    def test_fatigue_stops_at_the_limit(self) -> None:
        """疲れは limit で止まり、limit に達すると fatigue_reached_limit が真になる。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=3, limit=4)

        vitals.exert(rule)
        assert not vitals.fatigue_reached_limit(rule)
        vitals.exert(rule)
        vitals.exert(rule)

        assert vitals.fatigue_reached_limit(rule)
        vitals.rest(FatigueAmount(1), rule)
        assert not vitals.fatigue_reached_limit(rule)

    def test_rest_lowering_the_level_raises_event(self) -> None:
        """疲れた段階の人が休んで元気の段階に戻ると FatigueLevelChangedEvent をためる。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=4, limit=4)
        vitals.exert(rule)
        vitals.clear_events()

        vitals.rest(FatigueAmount(10), rule)

        [event] = vitals.get_events()
        assert isinstance(event, FatigueLevelChangedEvent)
        assert (event.level_before.name.value, event.level_after.name.value) == ("疲れた", "元気")

    def test_rest_without_level_change_raises_no_event(self) -> None:
        """段階が変わらない休みはイベントをためない。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=2, limit=4)
        vitals.exert(rule)
        vitals.clear_events()

        vitals.rest(FatigueAmount(1), rule)

        assert vitals.get_events() == []

    @pytest.mark.parametrize("make", [_fallen, _dead])
    def test_exert_while_not_alive_raises_domain_exception(self, make) -> None:
        """Down・Dead の人は体を使えず、PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            make().exert(_fatigue())

    @pytest.mark.parametrize("make", [_fallen, _dead])
    def test_rest_while_not_alive_raises_domain_exception(self, make) -> None:
        """Down・Dead の人は休めず、PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            make().rest(FatigueAmount(1), _fatigue())


def _fatigue_at_each_tick(*actions: Busy) -> list[int]:
    vitals = _vitals()
    vitals.exert(_fatigue(per_exertion=2))
    for action in actions:
        vitals.start_acting(action, _fatigue(per_exertion=0))
    left = []
    for tick in range(1, 5):
        vitals.pass_time(
            WorldTick(tick), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        left.append(vitals.fatigue().value)
    return left


class TestRecoveringFromFatigueAsTimePasses:
    """pass_time が、起きている人の疲れを 1 tick ごとに宣言した量だけ取り、空腹と状態の痛手のあとに取ることを保証する (#2615)。"""

    def test_fatigue_is_taken_off_by_the_declared_amount_every_tick(self) -> None:
        """疲れ 10 の人は、1 tick に 3 取れる世界で、tick ごとに 7、4、1 と下がり、0 より下へは行かない。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=10, limit=20, recovery=3)
        vitals.exert(rule)

        left = []
        for tick in range(1, 6):
            vitals.pass_time(
                WorldTick(tick), _death(), _hunger_that_does_not_grow(), rule, travelled=False, happened=UNWATCHED
            )
            left.append(vitals.fatigue().value)

        assert left == [7, 4, 1, 0, 0]

    def test_recovery_of_zero_takes_nothing_off(self) -> None:
        """取れる量を 0 と書いた世界では、時間が過ぎても疲れは変わらない。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=2, recovery=0)
        vitals.exert(rule)

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), rule, travelled=False, happened=UNWATCHED
        )

        assert vitals.fatigue() == FatigueAmount(2)

    def test_level_is_told_only_at_the_tick_it_changes(self) -> None:
        """疲れ 4 (疲れた) から 1 ずつ取れると、境目の 3 を下回った 2 tick 目だけ FatigueLevelChangedEvent をためる。"""
        vitals = _vitals()
        rule = _fatigue(per_exertion=4, limit=4)
        vitals.exert(rule)
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), rule, travelled=False, happened=UNWATCHED
        )
        assert vitals.get_events() == []
        vitals.pass_time(
            WorldTick(2), _death(), _hunger_that_does_not_grow(), rule, travelled=False, happened=UNWATCHED
        )

        [event] = vitals.get_events()
        assert isinstance(event, FatigueLevelChangedEvent)
        assert (event.level_before.name.value, event.level_after.name.value) == ("疲れた", "元気")

    def test_fatigue_stays_while_down_and_after_dying(self) -> None:
        """疲れ 2 で倒れた人は、倒れているあいだも、猶予が過ぎて死んだあとも、疲れが 2 のまま。"""
        vitals = _vitals()
        vitals.exert(_fatigue(per_exertion=2))
        vitals.take_damage(Damage(10), WorldTick(0), _STRUCK, happened=UNWATCHED)

        vitals.pass_time(
            WorldTick(1), _death(grace=2), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        while_down = vitals.fatigue()
        for tick in (2, 3):
            vitals.pass_time(
                WorldTick(tick),
                _death(grace=2),
                _hunger_that_does_not_grow(),
                _fatigue(),
                travelled=False,
                happened=UNWATCHED,
            )

        assert vitals.is_dead()
        assert (while_down, vitals.fatigue()) == (FatigueAmount(2), FatigueAmount(2))

    def test_person_felled_by_hunger_at_the_tick_does_not_recover(self) -> None:
        """空腹の痛手で倒れた tick には、疲れは取れない (空腹が先)。"""
        vitals = _vitals(current=1)
        vitals.exert(_fatigue(per_exertion=2))

        vitals.pass_time(WorldTick(1), _death(), _hunger(per_tick=3), _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.is_down()
        assert vitals.fatigue() == FatigueAmount(2)

    def test_person_felled_by_a_status_effect_at_the_tick_does_not_recover(self) -> None:
        """毒の痛手で倒れた tick には、疲れは取れない (状態の痛手が先)。"""
        vitals = _vitals(current=1)
        vitals.add_status_effect(status_effect("poisoned", expires_at=5))
        vitals.exert(_fatigue(per_exertion=2))

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        assert vitals.is_down()
        assert vitals.fatigue() == FatigueAmount(2)

    def test_action_using_body_keeps_fatigue_until_its_last_tick(self) -> None:
        """tick 0 に始めた長さ 2 の体を使う行為の途中 (tick 1 と 2) は疲れが取れず、終わったあとの tick 3 から取れる。"""
        assert _fatigue_at_each_tick(busy_until(WorldTick(2), UsesBody())) == [2, 2, 1, 0]

    def test_action_not_using_body_lets_fatigue_go_while_it_lasts(self) -> None:
        """体を使わない行為 (読むなど) は、途中の tick 1 と 2 でも疲れが取れる。"""
        assert _fatigue_at_each_tick(busy_until(WorldTick(2), DoesNotUseBody())) == [1, 0, 0, 0]

    def test_action_taking_no_time_lets_fatigue_go_from_the_next_tick(self) -> None:
        """体を使うが時間の掛からない行為のあとは、次の tick から疲れが取れる。"""
        assert _fatigue_at_each_tick(busy_until(WorldTick(0), UsesBody())) == [1, 0, 0, 0]

    def test_speaking_while_working_does_not_let_fatigue_go(self) -> None:
        """体を使う行為の途中で話しても、その行為が終わるまで疲れは取れない。"""
        assert _fatigue_at_each_tick(
            busy_until(WorldTick(2), UsesBody()), busy_until(WorldTick(0), DoesNotUseBody())
        ) == [2, 2, 1, 0]

    def test_person_who_travelled_through_the_tick_does_not_recover(self) -> None:
        """移動していた tick には、疲れは取れない。"""
        vitals = _vitals()
        vitals.exert(_fatigue(per_exertion=2))

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=True, happened=UNWATCHED
        )

        assert vitals.fatigue() == FatigueAmount(2)


class TestBusy:
    """start_action と is_busy が、行為を行っているあいだを表すことを保証する。"""

    def test_person_is_busy_until_the_given_tick(self) -> None:
        """tick 7 まで行っているなら、tick 6 では is_busy が真、tick 7 では偽。"""
        vitals = _vitals()

        vitals.start_action(busy_until(WorldTick(7)))

        assert vitals.is_busy(WorldTick(6))
        assert not vitals.is_busy(WorldTick(7))

    def test_start_action_raises_event(self) -> None:
        """初めての start_action は、いつまで行っているかと、前の行為が無かったことを持つ PersonBecameBusyEvent をためる。"""
        vitals = _vitals()

        vitals.start_action(busy_until(WorldTick(7)))

        [event] = vitals.get_events()
        assert isinstance(event, PersonBecameBusyEvent)
        assert (event.person, event.until, event.previous_until) == (_ALICE, WorldTick(7), NoPreviousAction())

    def test_starting_again_replaces_the_end_and_reports_the_previous_end(self) -> None:
        """もう一度 start_action を呼ぶと終わりの tick を置き換え、イベントに前の終わりを持たせる。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(7)))
        vitals.clear_events()

        vitals.start_action(busy_until(WorldTick(4)))

        assert not vitals.is_busy(WorldTick(5))
        [event] = vitals.get_events()
        assert isinstance(event, PersonBecameBusyEvent)
        assert (event.until, event.previous_until) == (WorldTick(4), WorldTick(7))

    def test_person_who_never_acted_is_not_busy(self) -> None:
        """一度も行為を始めていない人は is_busy が偽。"""
        assert not _vitals().is_busy(WorldTick(0))

    @pytest.mark.parametrize("make", [_fallen, _dead])
    def test_start_action_while_not_alive_raises_domain_exception(self, make) -> None:
        """Down・Dead の人は行為を始められず、PersonNotAliveException を投げる。"""
        with pytest.raises(PersonNotAliveException):
            make().start_action(busy_until(WorldTick(20)))


class TestStartActing:
    """start_acting が、行為を始めた人を体の使い方に応じて疲れさせ、行っているあいだを始め、去った人と気を失った人には何もしないことを保証する。"""

    def test_acting_while_busy_does_not_end_the_ongoing_action_early(self) -> None:
        """tick 7 まで行っている人が tick 2 までの行為を始めても、終わりは tick 7 のままで、PersonBecameBusyEvent は出ない。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(7)))
        vitals.clear_events()

        vitals.start_acting(busy_until(WorldTick(2), DoesNotUseBody()), _fatigue())

        assert vitals.is_busy(WorldTick(6))
        assert not [event for event in vitals.get_events() if isinstance(event, PersonBecameBusyEvent)]

    def test_acting_while_busy_keeps_what_the_person_is_doing(self) -> None:
        """探している最中 (tick 7 まで) にささやいても (tick 2 まで)、tick 6 にしていることは探すのまま。"""
        vitals = _vitals()
        searching = Busy(
            until=WorldTick(7),
            doing=TextAboutPeople(TextWithUnassignedPeople("探している"), {}),
            exertion=UsesBody(),
        )
        vitals.start_action(searching)

        vitals.start_acting(busy_until(WorldTick(2), DoesNotUseBody()), _fatigue())

        assert vitals.doing_at(WorldTick(6)) == searching

    def test_nothing_is_being_done_once_the_action_has_ended(self) -> None:
        """tick 7 までの行為は、tick 7 にはもうしていることにならない。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(7)))

        assert vitals.doing_at(WorldTick(7)) == NotBusy()

    def test_action_using_body_tires_and_makes_busy(self) -> None:
        """UsesBody の行為は疲れを per_exertion だけ増やし、渡した tick まで行っているあいだにする。"""
        vitals = _vitals()

        vitals.start_acting(busy_until(WorldTick(3), UsesBody()), _fatigue(per_exertion=2))

        assert vitals.fatigue() == FatigueAmount(2)
        assert vitals.is_busy(WorldTick(2))

    def test_action_not_using_body_makes_busy_without_tiring(self) -> None:
        """DoesNotUseBody の行為は疲れを増やさず、行っているあいだだけを始める。"""
        vitals = _vitals()

        vitals.start_acting(busy_until(WorldTick(3), DoesNotUseBody()), _fatigue(per_exertion=2))

        assert vitals.fatigue() == FatigueAmount(0)
        assert vitals.is_busy(WorldTick(2))

    def test_person_who_fell_by_the_action_is_neither_tired_nor_busy(self) -> None:
        """自分の行為の効果で気を失った人は、体を使う tick 30 までの行為でも、疲れも行っているあいだも持たず、イベントもためない。"""
        vitals = _fallen()
        vitals.clear_events()

        vitals.start_acting(busy_until(WorldTick(30), UsesBody()), _fatigue(per_exertion=2))

        assert vitals.fatigue() == FatigueAmount(0)
        assert not vitals.is_busy(WorldTick(29))
        assert vitals.get_events() == []

    def test_dead_person_acting_changes_nothing(self) -> None:
        """死んだ人 (去った人として行う) が行為を始めても、疲れも行っているあいだも変わらず、イベントもためない。"""
        vitals = _dead()
        vitals.clear_events()

        vitals.start_acting(busy_until(WorldTick(30), UsesBody()), _fatigue())

        assert not vitals.is_busy(WorldTick(29))
        assert vitals.get_events() == []


class TestAddingStatusEffects:
    """状態を付けると、種類ごとに 1 つだけ持ち、遅いほうの期限が残ることを保証する。"""

    def test_first_one_raises_event_without_previous(self) -> None:
        """かかっていない種類を付けると、前の状態が無いことを示す StatusEffectAddedEvent をためる。"""
        vitals = _vitals()
        bleeding = status_effect("bleeding", expires_at=10)

        vitals.add_status_effect(bleeding)

        [event] = vitals.get_events()
        assert isinstance(event, StatusEffectAddedEvent)
        assert (event.person, event.effect, event.replaced, event.felt) == (
            _ALICE,
            bleeding,
            NoPreviousStatusEffect(),
            True,
        )

    def test_later_expiry_replaces_the_earlier(self) -> None:
        """tick 5 までの出血に tick 10 までの出血を付けると tick 10 までになり、イベントは前の状態を持つ。"""
        vitals = _vitals()
        first, second = status_effect("bleeding", expires_at=5), status_effect("bleeding", expires_at=10)
        vitals.add_status_effect(first)
        vitals.clear_events()

        vitals.add_status_effect(second)

        [event] = vitals.get_events()
        assert isinstance(event, StatusEffectAddedEvent)
        assert (event.effect, event.replaced) == (second, first)
        assert vitals.felt_status_effects() == (second,)

    @pytest.mark.parametrize("again", [8, 12])
    def test_expiry_not_later_changes_nothing(self, again: int) -> None:
        """tick 12 までの出血に tick 8 や同じ tick 12 までの出血を付けても、tick 12 までのままで、イベントもためない。"""
        vitals = _vitals()
        longer = status_effect("bleeding", expires_at=12)
        vitals.add_status_effect(longer)
        vitals.clear_events()

        vitals.add_status_effect(status_effect("bleeding", expires_at=again))

        assert vitals.felt_status_effects() == (longer,)
        assert vitals.get_events() == []

    def test_fallen_person_receives_it_without_feeling_it(self) -> None:
        """倒れた人にも状態は付くが、感じなかった始まりになり、本人が感じている状態には並ばない。起こされると並ぶ。"""
        vitals = _fallen()
        vitals.clear_events()
        bleeding = status_effect("bleeding", expires_at=30)

        vitals.add_status_effect(bleeding)

        assert [event.felt for event in vitals.get_events()] == [False]
        assert vitals.felt_status_effects() == ()
        vitals.revive(Rate(0.5), WorldTick(6))
        assert vitals.felt_status_effects() == (bleeding,)

    def test_dead_person_is_refused(self) -> None:
        """死んだ人に付けると PersonNotAliveException を投げ、イベントをためない。"""
        vitals = _dead()
        vitals.clear_events()

        with pytest.raises(PersonNotAliveException):
            vitals.add_status_effect(status_effect("bleeding", expires_at=30))

        assert vitals.get_events() == []


class TestTimePassingWithStatusEffects:
    """時間が進むと、かかっている状態が宣言された痛手を与え、期限で終わることを保証する。"""

    def test_hurts_every_tick_through_the_tick_it_ends(self) -> None:
        """tick 3 まで毎 tick 2 の毒は、tick 1・2・3 に 2 ずつ痛手を与え、tick 3 の痛手のあとに終わる。tick 4 には何も起きない。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("venom", expires_at=3, damage_per_tick=2))

        hp = []
        for tick in (1, 2, 3, 4):
            vitals.clear_events()
            vitals.pass_time(
                WorldTick(tick), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
            )
            hp.append(vitals.hp().current)
            if tick == 3:
                at_the_end = vitals.get_events()

        assert hp == [8, 6, 4, 4]
        assert [type(event) for event in at_the_end] == [PersonDamagedEvent, StatusEffectEndedEvent]
        assert at_the_end[0].cause == SufferedStatusEffect(StatusEffectType("venom"))
        assert at_the_end[1].felt is True
        assert vitals.felt_status_effects() == ()
        assert vitals.get_events() == []

    def test_different_kinds_hurt_together_in_name_order_and_end_apart(self) -> None:
        """tick 1 までの venom (2) と tick 2 までの bleeding (1) は、付けた順でなく名前の順に痛手を与え、別々に終わる。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("venom", expires_at=1, damage_per_tick=2))
        bleeding = status_effect("bleeding", expires_at=2)
        vitals.add_status_effect(bleeding)
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        hurts = [event for event in vitals.get_events() if isinstance(event, PersonDamagedEvent)]
        assert [hurt.cause for hurt in hurts] == [
            SufferedStatusEffect(StatusEffectType("bleeding")),
            SufferedStatusEffect(StatusEffectType("venom")),
        ]
        assert vitals.hp().current == 7
        assert vitals.felt_status_effects() == (bleeding,)

    def test_person_felled_by_it_is_down_by_that_cause_and_the_next_one_does_not_hurt(self) -> None:
        """HP 1 の人は bleeding の痛手で倒れ、倒れた理由は bleeding。続く venom は痛手を与えず、倒れてからの tick にも痛手は無い。"""
        vitals = _vitals()
        vitals.take_damage(Damage(9), WorldTick(0), _STRUCK, happened=UNWATCHED)
        vitals.add_status_effect(status_effect("bleeding", expires_at=9))
        vitals.add_status_effect(status_effect("venom", expires_at=9))
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        vitals.pass_time(
            WorldTick(2), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        assert vitals.life_state() == Down(
            fell_at=WorldTick(1), cause=SufferedStatusEffect(StatusEffectType("bleeding"))
        )
        assert [type(event) for event in vitals.get_events()] == [PersonDamagedEvent, PersonFellEvent]

    def test_no_grace_means_dying_at_the_same_tick(self) -> None:
        """倒れてからの猶予が 0 の世界では、状態の痛手で倒れた人は同じ tick に死ぬ。"""
        vitals = _vitals()
        vitals.take_damage(Damage(9), WorldTick(0), _STRUCK, happened=UNWATCHED)
        vitals.add_status_effect(status_effect("bleeding", expires_at=9))

        vitals.pass_time(
            WorldTick(1), _death(grace=0), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        assert vitals.life_state() == Dead(died_at=WorldTick(1))

    def test_starving_person_falls_by_hunger_before_the_status_effect_hurts(self) -> None:
        """飢えの痛手と状態の痛手のどちらでも倒れる tick には、飢えで倒れ、状態の痛手は受けない。"""
        vitals = _vitals()
        vitals.take_damage(Damage(9), WorldTick(0), _STRUCK, happened=UNWATCHED)
        vitals.add_status_effect(status_effect("bleeding", expires_at=9))
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(1),
            _death(),
            _hunger(per_tick=100, limit=100, starvation=1),
            _fatigue(),
            travelled=False,
            happened=UNWATCHED,
        )

        assert vitals.life_state() == Down(fell_at=WorldTick(1), cause=Starvation())

    def test_expiry_passes_while_down_and_the_rest_hurts_after_waking(self) -> None:
        """倒れているあいだも期限は進む。tick 4 までの出血は tick 3 に起こされると tick 4 に 1 回だけ痛手を与えて終わる。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("bleeding", expires_at=4))
        vitals.take_damage(Damage(10), WorldTick(1), _STRUCK, happened=UNWATCHED)
        vitals.pass_time(
            WorldTick(2), _death(grace=9), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        vitals.pass_time(
            WorldTick(3), _death(grace=9), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        vitals.revive(Rate(0.5), WorldTick(3))

        vitals.pass_time(
            WorldTick(4), _death(grace=9), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        assert vitals.hp().current == 4
        assert vitals.felt_status_effects() == ()

    def test_end_while_down_stays_unfelt_even_when_woken_at_the_same_tick(self) -> None:
        """倒れているあいだに期限が来た状態の終わりは、同じ tick にそのあと起こされても、感じなかった終わりのまま。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("bleeding", expires_at=4))
        vitals.take_damage(Damage(10), WorldTick(1), _STRUCK, happened=UNWATCHED)
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(4), _death(grace=9), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        vitals.revive(Rate(0.5), WorldTick(4))

        ended, _ = vitals.get_events()
        assert isinstance(ended, StatusEffectEndedEvent)
        assert ended.felt is False

    def test_it_ends_on_time_on_a_dead_person(self) -> None:
        """死んだ人の状態も、期限の tick に痛手を与えずに終わる。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("bleeding", expires_at=7))
        vitals.die_on_the_spot(WorldTick(5), happened=UNWATCHED)
        vitals.clear_events()

        vitals.pass_time(
            WorldTick(7),
            _death(grace=99),
            _hunger_that_does_not_grow(),
            _fatigue(),
            travelled=False,
            happened=UNWATCHED,
        )

        assert [type(event) for event in vitals.get_events()] == [StatusEffectEndedEvent]


class TestCuringStatusEffects:
    """治すと、その種類の状態だけがその場で終わることを保証する。"""

    def test_cured_one_ends_and_hurts_no_more_while_the_other_stays(self) -> None:
        """venom (毎 tick 2) と bleeding (毎 tick 1) の venom を治すと、venom だけが感じた終わりになり、次の tick は bleeding の 1 だけ痛む。"""
        vitals = _vitals()
        venom, bleeding = status_effect("venom", expires_at=9, damage_per_tick=2), status_effect("bleeding", 9)
        vitals.add_status_effect(venom)
        vitals.add_status_effect(bleeding)
        vitals.clear_events()

        vitals.cure_status_effect(StatusEffectType("venom"))

        [ended] = vitals.get_events()
        assert isinstance(ended, StatusEffectEndedEvent)
        assert (ended.person, ended.effect, ended.felt) == (_ALICE, venom, True)
        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )
        assert vitals.hp().current == 9
        assert vitals.felt_status_effects() == (bleeding,)

    def test_curing_what_the_person_does_not_have_changes_nothing(self) -> None:
        """bleeding だけの人の venom を治しても、断らず、イベントもためず、bleeding は残る。"""
        vitals = _vitals()
        bleeding = status_effect("bleeding", expires_at=9)
        vitals.add_status_effect(bleeding)
        vitals.clear_events()

        vitals.cure_status_effect(StatusEffectType("venom"))

        assert vitals.get_events() == []
        assert vitals.felt_status_effects() == (bleeding,)

    def test_cured_at_the_tick_it_ended_it_ends_only_once(self) -> None:
        """tick 1 で期限の来た出血を、同じ tick にそのあと治しても、終わりは期限の 1 回だけ。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("bleeding", expires_at=1))
        vitals.pass_time(
            WorldTick(1), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        vitals.cure_status_effect(StatusEffectType("bleeding"))

        assert [type(event) for event in vitals.get_events()].count(StatusEffectEndedEvent) == 1

    def test_fallen_person_is_cured_without_feeling_it(self) -> None:
        """倒れた人の出血も治せて、感じなかった終わりになる。起こされても出血は無い。"""
        vitals = _fallen()
        vitals.add_status_effect(status_effect("bleeding", expires_at=30))
        vitals.clear_events()

        vitals.cure_status_effect(StatusEffectType("bleeding"))

        assert [event.felt for event in vitals.get_events()] == [False]
        assert not vitals.has_status_effect(StatusEffectType("bleeding"))

    def test_dead_person_is_refused(self) -> None:
        """死んだ人の出血を治そうとすると PersonNotAliveException を投げ、イベントをためない。"""
        vitals = _vitals()
        vitals.add_status_effect(status_effect("bleeding", expires_at=30))
        vitals.die_on_the_spot(WorldTick(1), happened=UNWATCHED)
        vitals.clear_events()

        with pytest.raises(PersonNotAliveException):
            vitals.cure_status_effect(StatusEffectType("bleeding"))

        assert vitals.get_events() == []


class TestLooksToOthers:
    """起きている人の見た目が、疲れの段階の見た目と、かかっている状態の見た目の順に並ぶことを保証する。"""

    def test_fatigue_comes_before_status_effects_in_name_order(self) -> None:
        """疲れていて、venom と bleeding にかかった人は、疲れ、bleeding、venom の見た目を持つ。見た目を書かない chill は並ばない。"""
        tired = FatigueRule(
            per_exertion=FatigueAmount(60),
            recovery_per_tick=FatigueAmount(1),
            limit=FatigueAmount(100),
            levels=(FatigueLevel(FatigueAmount(0), FatigueLevelName("疲労"), seen_as=DisplayName("疲れている")),),
        )
        vitals = _vitals()
        for effect in (
            status_effect("venom", expires_at=9, seen_as="青ざめている"),
            status_effect("bleeding", expires_at=9, seen_as="血を流している"),
            status_effect("chill", expires_at=9),
        ):
            vitals.add_status_effect(effect)

        assert vitals.looks_to_others(tired) == (
            DisplayName("疲れている"),
            DisplayName("血を流している"),
            DisplayName("青ざめている"),
        )


class TestRefusalsLeaveStateUnchanged:
    """断った操作が体の状態を変えないことを保証する。"""

    def test_refused_damage_leaves_the_fallen_state(self) -> None:
        """倒れた人への痛手を断ったあとも、倒れた tick と原因は変わらない。"""
        vitals = _fallen(at=5)

        with pytest.raises(PersonNotAliveException):
            vitals.take_damage(Damage(1), WorldTick(6), WorldHappening(), happened=UNWATCHED)

        assert vitals.memento().life_state == Down(fell_at=WorldTick(5), cause=_STRUCK)


class TestHungerAndFatigueReadings:
    """PersonVitals.hunger / fatigue が、いまの空腹と疲れの量を答えることを保証する。"""

    def test_start_with_no_hunger_and_no_fatigue(self) -> None:
        """始めたばかりの人の空腹と疲れは、どちらも 0。"""
        vitals = _vitals()

        assert vitals.hunger() == HungerAmount(0)
        assert vitals.fatigue() == FatigueAmount(0)

    def test_hunger_grows_as_time_passes(self) -> None:
        """1 tick に 1 ずつ空腹が進む規則で 2 tick 過ごすと、空腹は 2。"""
        vitals = _vitals()

        vitals.pass_time(WorldTick(1), _death(), _hunger(per_tick=1), _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.pass_time(WorldTick(2), _death(), _hunger(per_tick=1), _fatigue(), travelled=False, happened=UNWATCHED)

        assert vitals.hunger() == HungerAmount(2)

    def test_fatigue_grows_with_exertion(self) -> None:
        """1 回体を使うと 2 疲れる規則で 1 回体を使うと、疲れは 2。"""
        vitals = _vitals()

        vitals.exert(_fatigue(per_exertion=2))

        assert vitals.fatigue() == FatigueAmount(2)


class TestChangeSinceShown:
    """PersonVitals が、最後に本人へ見せた HP・空腹・疲労を覚え、そこからの増減を返すことを保証する。"""

    def test_nothing_shown_yet_has_no_change(self) -> None:
        """まだ一度も見せていない人は、傷ついていても増減 0 を返す。"""
        vitals = _vitals()
        vitals.take_damage(Damage(3), WorldTick(0), WorldHappening(), happened=UNWATCHED)

        assert vitals.change_since_shown() == BodyChange(hp=0, hunger=0, fatigue=0)

    def test_change_is_taken_from_what_was_shown_last(self) -> None:
        """見せたあとに 3 傷つき、空腹が 1 増え、疲れが 2 増えると、増減は HP -3・空腹 +1・疲労 +2 になる。"""
        vitals = _vitals()
        vitals.note_shown()

        vitals.take_damage(Damage(3), WorldTick(0), WorldHappening(), happened=UNWATCHED)
        vitals.pass_time(WorldTick(1), _death(), _hunger(), _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.exert(_fatigue())

        assert vitals.change_since_shown() == BodyChange(hp=-3, hunger=1, fatigue=2)

    def test_showing_again_resets_the_change(self) -> None:
        """傷ついたあとにもう一度見せると、増減は 0 に戻り、見せた値を持つ PersonBodyShownEvent がたまる。"""
        vitals = _vitals()
        vitals.note_shown()
        vitals.take_damage(Damage(3), WorldTick(0), WorldHappening(), happened=UNWATCHED)
        vitals.clear_events()

        vitals.note_shown()

        assert vitals.change_since_shown() == BodyChange(hp=0, hunger=0, fatigue=0)
        (event,) = vitals.get_events()
        assert isinstance(event, PersonBodyShownEvent)
        assert event.shown == ShownBody(
            hp=HitPoints(current=7, maximum=10), hunger=HungerAmount(0), fatigue=FatigueAmount(0)
        )


class TestOccupantInWorld:
    """PersonVitals.occupant_in_world が、体の生死と去った人が動く世界かで、世界の中で居場所を持つ主を答えることを保証する。"""

    @pytest.mark.parametrize("make", [_vitals, _fallen])
    @pytest.mark.parametrize("departed_persons_act", [True, False])
    def test_living_or_fallen_person_is_body(
        self, make: Callable[[], PersonVitals], departed_persons_act: bool
    ) -> None:
        """起きている人と倒れた人は、去った人が動く世界でも動かない世界でも PersonBody。"""
        assert make().occupant_in_world(departed_persons_act) == PersonBody(_ALICE)

    def test_dead_person_is_departed_when_departed_persons_act(self) -> None:
        """体が死んだ人は、去った人が動く世界では DepartedPerson。"""
        assert _dead().occupant_in_world(True) == DepartedPerson(_ALICE)

    def test_dead_person_is_body_when_departed_persons_do_not_act(self) -> None:
        """体が死んだ人は、去った人が動かない世界では PersonBody。"""
        assert _dead().occupant_in_world(False) == PersonBody(_ALICE)


_DESIGN = compose_world(
    nouns(
        spots=(spot("beach"),),
        characters=(character("alice", "beach"), character("bob", "beach")),
        status_effects=(status_effect_declaration("poisoned"),),
    )
)
_POISONED = StatusEffectType("poisoned")


def _memento(
    person: PersonId = _ALICE,
    hp: int = 10,
    life_state: Alive | Down | Dead = Alive(),
    status_effects: frozenset[StatusEffectMemento] = frozenset(),
) -> PersonVitalsMemento:
    return PersonVitalsMemento(
        person=person,
        hp=HitPoints(current=hp, maximum=10),
        life_state=life_state,
        hunger=HungerAmount(0),
        fatigue=FatigueAmount(0),
        status_effects=status_effects,
        busy=NotBusy(),
        last_shown=NothingShownYet(),
    )


class TestPersonVitalsMemento:
    """PersonVitals を memento から作り直すと、HP・生死・空腹・疲れ・状態異常・手の塞がりが元と同じになり、イベントは出ないことを保証する。"""

    def test_rebuilt_fallen_person_is_down_by_the_same_cause(self) -> None:
        """tick 5 に bob に殴られて倒れた alice を作り直すと、tick 5 に bob に殴られて倒れたままで、動けない。"""
        rebuilt = rebuilt_from_memento(_fallen(at=5), _DESIGN.nouns)

        assert rebuilt.memento().life_state == Down(fell_at=WorldTick(5), cause=_STRUCK)
        assert not rebuilt.can_act()

    def test_rebuilt_dead_person_stays_dead(self) -> None:
        """死んだ alice を作り直すと、死んだときの tick を持ったまま死んでいる。"""
        rebuilt = rebuilt_from_memento(_dead(), _DESIGN.nouns)

        assert rebuilt.memento().life_state == Dead(died_at=WorldTick(7))

    def test_rebuilt_vitals_answer_like_the_original(self) -> None:
        """傷を負い、空腹と疲れがたまり、毒にかかり、tick 9 まで手が塞がった alice を作り直すと、memento も問い合わせの答えも元と同じ。"""
        vitals = _vitals()
        vitals.take_damage(Damage(3), WorldTick(1), _STRUCK, happened=UNWATCHED)
        vitals.pass_time(WorldTick(2), _death(), _hunger(), _fatigue(), travelled=False, happened=UNWATCHED)
        vitals.exert(_fatigue())
        vitals.add_status_effect(status_effect("poisoned", expires_at=4))
        vitals.start_action(busy_until(WorldTick(9)))

        rebuilt = rebuilt_from_memento(vitals, _DESIGN.nouns)

        assert rebuilt.memento() == vitals.memento()
        assert rebuilt.memento() != _vitals().memento()
        assert rebuilt.person == _ALICE
        assert rebuilt.hp() == HitPoints(current=7, maximum=10)
        assert rebuilt.hunger() == HungerAmount(1)
        assert rebuilt.fatigue() == FatigueAmount(2)
        assert rebuilt.is_busy(WorldTick(8))
        assert not rebuilt.is_busy(WorldTick(9))

    def test_rebuilt_status_effect_expires_at_the_same_tick(self) -> None:
        """tick 4 に切れる毒にかかった alice を作り直してから tick 4 まで進めると、痛手のあとに同じ毒の切れたイベントが出る。"""
        vitals = _vitals()
        poison = status_effect("poisoned", expires_at=4)
        vitals.add_status_effect(poison)
        rebuilt = rebuilt_from_memento(vitals, _DESIGN.nouns)

        rebuilt.pass_time(
            WorldTick(4), _death(), _hunger_that_does_not_grow(), _fatigue(), travelled=False, happened=UNWATCHED
        )

        assert [type(e) for e in rebuilt.get_events()] == [PersonDamagedEvent, StatusEffectEndedEvent]
        assert rebuilt.get_events()[1].effect == poison

    def test_rebuilding_records_no_event(self) -> None:
        """傷を負って倒れたあとの memento から作り直しても、作り直したものはイベントをためていない。"""
        vitals = _vitals()
        vitals.take_damage(Damage(10), WorldTick(1), _STRUCK, happened=UNWATCHED)

        assert rebuilt_from_memento(vitals, _DESIGN.nouns).get_events() == []


class TestPersonVitalsMementoRefusals:
    """PersonVitals の memento が、宣言に無い人や同じ状態異常の重なりを持つとき、作り直しを断ることを保証する。"""

    def test_person_not_declared_is_refused(self) -> None:
        """宣言に無い carol の memento から作り直すと、UndeclaredNounException を投げる。"""
        with pytest.raises(UndeclaredNounException):
            PersonVitals.from_memento(_memento(person=PersonId("carol")), _DESIGN.nouns)

    def test_fall_cause_by_undeclared_person_is_refused(self) -> None:
        """宣言に無い carol に殴られて倒れている memento から作り直すと、UndeclaredNounException を投げる。"""
        fallen = Down(fell_at=WorldTick(1), cause=StruckByPerson(PersonId("carol")))

        with pytest.raises(UndeclaredNounException):
            PersonVitals.from_memento(_memento(hp=0, life_state=fallen), _DESIGN.nouns)

    def test_undeclared_status_effect_is_refused(self) -> None:
        """宣言に無い状態にかかっている memento から作り直すと、黙って消さずに UndeclaredNounException を投げる。"""
        chilled = StatusEffectMemento(StatusEffectType("chilled"), expires_at=WorldTick(4))

        with pytest.raises(UndeclaredNounException):
            PersonVitals.from_memento(_memento(status_effects=frozenset({chilled})), _DESIGN.nouns)

    def test_fall_cause_by_undeclared_status_effect_is_refused(self) -> None:
        """宣言に無い状態で倒れている memento から作り直すと、UndeclaredNounException を投げる。"""
        fallen = Down(fell_at=WorldTick(1), cause=SufferedStatusEffect(StatusEffectType("chilled")))

        with pytest.raises(UndeclaredNounException):
            PersonVitals.from_memento(_memento(hp=0, life_state=fallen), _DESIGN.nouns)

    def test_alive_with_zero_hit_points_is_refused(self) -> None:
        """HP 0 で起きている alice の memento から作り直すと、HitPointsDoNotMatchLifeStateException を投げる。"""
        with pytest.raises(HitPointsDoNotMatchLifeStateException):
            PersonVitals.from_memento(_memento(hp=0, life_state=Alive()), _DESIGN.nouns)

    def test_down_with_hit_points_left_is_refused(self) -> None:
        """HP が 3 残ったまま倒れている alice の memento から作り直すと、HitPointsDoNotMatchLifeStateException を投げる。"""
        fallen = Down(fell_at=WorldTick(1), cause=_STRUCK)

        with pytest.raises(HitPointsDoNotMatchLifeStateException):
            PersonVitals.from_memento(_memento(hp=3, life_state=fallen), _DESIGN.nouns)

    def test_dead_with_hit_points_left_is_refused(self) -> None:
        """HP が 3 残ったまま死んでいる alice の memento から作り直すと、HitPointsDoNotMatchLifeStateException を投げる。"""
        with pytest.raises(HitPointsDoNotMatchLifeStateException):
            PersonVitals.from_memento(_memento(hp=3, life_state=Dead(died_at=WorldTick(7))), _DESIGN.nouns)

    def test_constructing_with_same_status_effect_kind_twice_is_refused(self) -> None:
        """切れる tick だけが違う毒を 2 つ渡して PersonVitals を作ると、StatusEffectKindRepeatedException を投げる。"""
        poisons = frozenset({status_effect("poisoned", expires_at=4), status_effect("poisoned", expires_at=6)})

        with pytest.raises(StatusEffectKindRepeatedException):
            PersonVitals(
                _ALICE,
                HitPoints(current=10, maximum=10),
                Alive(),
                HungerAmount(0),
                FatigueAmount(0),
                poisons,
                NotBusy(),
                NothingShownYet(),
            )

    def test_same_status_effect_kind_twice_is_refused(self) -> None:
        """切れる tick だけが違う毒を 2 つ持つ memento から作り直すと、操作が断るのと同じ StatusEffectKindRepeatedException を投げる。"""
        memento = _memento(
            status_effects=frozenset(
                {
                    StatusEffectMemento(_POISONED, expires_at=WorldTick(4)),
                    StatusEffectMemento(_POISONED, expires_at=WorldTick(6)),
                }
            )
        )

        with pytest.raises(StatusEffectKindRepeatedException):
            PersonVitals.from_memento(memento, _DESIGN.nouns)


_IN_THE_SQUARE = AtSpot(spot=SpotId("square"), section=OpenArea())


class TestPerceiverAt:
    """PersonVitals.perceiver_at が、生死と死んだ人が去った人として動く世界かで、知覚する人の形を決める挙動を保証する。"""

    def test_alive_person_perceives_as_living_and_awake(self) -> None:
        """生きている人は、渡した居場所と耳を澄ましているかを持つ、起きている LivingPerceiver になる。"""
        vitals = _vitals()

        perceiver = vitals.perceiver_at(_IN_THE_SQUARE, departed_persons_act=False, attentive=True)

        assert perceiver == LivingPerceiver(person=_ALICE, life=Alive(), location=_IN_THE_SQUARE, attentive=True)

    def test_fallen_person_perceives_as_living_and_down(self) -> None:
        """倒れている人は、倒れた tick と原因を持つ Down の LivingPerceiver になる。"""
        vitals = _fallen(at=5)

        perceiver = vitals.perceiver_at(_IN_THE_SQUARE, departed_persons_act=False, attentive=False)

        assert perceiver == LivingPerceiver(
            person=_ALICE, life=Down(fell_at=WorldTick(5), cause=_STRUCK), location=_IN_THE_SQUARE, attentive=False
        )

    def test_dead_person_perceives_as_departed_when_departed_persons_act(self) -> None:
        """死んだ人は、去った人として動く世界では DepartedPerceiver になる。"""
        vitals = _dead()

        perceiver = vitals.perceiver_at(_IN_THE_SQUARE, departed_persons_act=True, attentive=False)

        assert perceiver == DepartedPerceiver(person=_ALICE, location=_IN_THE_SQUARE)

    def test_dead_person_perceives_nothing_when_departed_persons_do_not_act(self) -> None:
        """死んだ人は、去った人として動かない世界では、居場所を持たない DeadPerceiver になる。"""
        vitals = _dead()

        perceiver = vitals.perceiver_at(_IN_THE_SQUARE, departed_persons_act=False, attentive=False)

        assert perceiver == DeadPerceiver(person=_ALICE)


class TestActsInLivingBody:
    """acts_in_living_body が、生きていて結末が未決の人だけを、生きた体で動ける人と答えることを保証する。"""

    @pytest.mark.parametrize(
        ("vitals", "outcome_undecided", "acts"),
        [
            (_vitals, True, True),
            (_vitals, False, False),
            (_fallen, True, False),
            (_dead, True, False),
        ],
        ids=["alive_and_undecided", "alive_but_outcome_decided", "fallen", "dead"],
    )
    def test_only_the_living_with_undecided_outcome_act_in_their_body(
        self, vitals: Callable[[], PersonVitals], outcome_undecided: bool, acts: bool
    ) -> None:
        """生きていて結末が未決なら真。結末が決まった人・気を失った人・死んだ人は偽。"""
        assert vitals().acts_in_living_body(outcome_undecided) is acts


class TestReadinessToAct:
    """readiness_to_act が、生きた体で動けるか・移動の途中か・行為の最中かから、ターンを回せるかを答えることを保証する。"""

    def test_person_with_nothing_going_on_is_free_to_act(self) -> None:
        """生きていて結末が未決で、何もしていない人は FreeToAct。"""
        assert _vitals().readiness_to_act(WorldTick(0), outcome_undecided=True, travelling=False) == FreeToAct()

    def test_person_busy_until_later_is_in_the_middle_of_action(self) -> None:
        """tick 3 まで行為を続ける人は、tick 1 に InTheMiddleOfAction。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(3)))

        assert vitals.readiness_to_act(WorldTick(1), outcome_undecided=True, travelling=False) == InTheMiddleOfAction()

    def test_person_busy_on_the_way_is_travelling_between_spots(self) -> None:
        """tick 3 まで行為を続け、通路の上にいる人は、tick 1 に InTheMiddleOfAction ではなく TravellingBetweenSpots。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(3)))

        assert (
            vitals.readiness_to_act(WorldTick(1), outcome_undecided=True, travelling=True) == TravellingBetweenSpots()
        )

    def test_person_on_the_way_whose_outcome_is_decided_is_unable_to_act(self) -> None:
        """結末が決まった人は、通路の上にいても UnableToAct。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(3)))

        assert vitals.readiness_to_act(WorldTick(1), outcome_undecided=False, travelling=True) == UnableToAct()

    def test_person_whose_outcome_is_decided_is_unable_even_when_busy(self) -> None:
        """結末が決まった人は、行為の最中でも UnableToAct。"""
        vitals = _vitals()
        vitals.start_action(busy_until(WorldTick(3)))

        assert vitals.readiness_to_act(WorldTick(1), outcome_undecided=False, travelling=False) == UnableToAct()

    @pytest.mark.parametrize("vitals", [_fallen, _dead], ids=["fallen", "dead"])
    def test_person_not_in_living_body_is_unable_to_act(self, vitals: Callable[[], PersonVitals]) -> None:
        """気を失った人と死んだ人は UnableToAct。"""
        assert vitals().readiness_to_act(WorldTick(9), outcome_undecided=True, travelling=False) == UnableToAct()
