from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Actor, EachPerson, Subject, SubjectKind, Target
from ai_rpg_world.game_world.domain.effect.body_effects import (
    DamageEffect,
    HealEffect,
    KillEffect,
    RestEffect,
    ReviveEffect,
    SatisfyHungerEffect,
)
from ai_rpg_world.game_world.domain.effect.combined_effects import (
    ConditionalEffect,
    ForEveryoneEffect,
    NoEffect,
    SequenceEffect,
)
from ai_rpg_world.game_world.domain.effect.effect import Effect
from ai_rpg_world.game_world.domain.effect.item_effects import GiveItemEffect, TakeItemEffect
from ai_rpg_world.game_world.domain.exception.effect_exception import EffectBeginningNotMarkedException
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
from ai_rpg_world.game_world.domain.exception.person_exception import PersonNotAliveException
from ai_rpg_world.game_world.domain.person import (
    Alive,
    Dead,
    Died,
    Down,
    PersonVitals,
    StruckByPerson,
    WorldHappening,
)
from ai_rpg_world.game_world.domain.person.person_vitals_events import (
    PersonDamagedEvent,
    PersonDiedEvent,
    PersonFellEvent,
    PersonVitalsEvent,
)
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    FatigueAmount,
    HealAmount,
    HitPoints,
    HungerAmount,
    PersonId,
    Rate,
    WorldTick,
)
from tests.game_world.domain.effect._builders import (
    ALICE,
    BOB,
    CAROL,
    WORLD,
    EachPersonIsOneOf,
    FixedTruth,
    inventory,
    item_spec,
    vitals,
)
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_in_memory import with_everyone_placed, world_in_memory

_APPLE = item_spec("apple")
_ROPE = item_spec("rope")
_NOW = WorldTick(0)
_ALICE_ACTS_ON_BOB = ActionAttemptForTests(actor_id=ALICE, target=BOB)
_ALICE_AND_BOB = PeopleSelection(EachPersonIsOneOf(frozenset({ALICE, BOB})))


def _fells(who: Subject) -> DamageEffect:
    return DamageEffect(who, Damage(10))


def _heals(who: Subject) -> HealEffect:
    return HealEffect(who, HealAmount(3))


def _further_body_effects(who: Subject) -> list[Effect]:
    return [
        DamageEffect(who, Damage(1)),
        _heals(who),
        SatisfyHungerEffect(who, HungerAmount(5)),
        RestEffect(who, FatigueAmount(5)),
    ]


_FURTHER_IDS = ["damage", "heal", "satisfy_hunger", "rest"]


def _already_down(person: PersonId) -> PersonVitals:
    body = vitals(person)
    body.take_damage(Damage(10), _NOW, StruckByPerson(ALICE), happened=UNWATCHED)
    body.clear_events()
    return body


def _world(*, bob: PersonVitals | None = None) -> WorldSession:
    return with_everyone_placed(
        world_in_memory(
            world=WORLD,
            people=(ALICE, BOB, CAROL),
            vitals=(vitals(ALICE), bob if bob is not None else vitals(BOB), vitals(CAROL)),
            inventories=(inventory(ALICE), inventory(BOB), inventory(CAROL)),
        )
    )


def _apply(world: WorldSession, *steps: Effect) -> tuple[DomainEvent, ...]:
    """並べた効果を 1 つの効果として当て、その間に出たイベントを返す。"""
    aggregates = world.aggregates().for_one_effect()
    SequenceEffect(steps).apply(world.facts(), aggregates, _ALICE_ACTS_ON_BOB)
    return aggregates.events_in_this_effect()


def _life_of(world: WorldSession, person: PersonId) -> object:
    return world.aggregates().vitals(person).life_state()


def _hp_of(world: WorldSession, person: PersonId) -> int:
    return world.aggregates().vitals(person).hp().current


def _apples_of(world: WorldSession, person: PersonId) -> int:
    return len(world.aggregates().inventory(person).items())


class TestFurtherBodyEffectsAreSkipped:
    """1 つの効果の途中で倒れるか死んだ人への、続く痛手・回復・満腹・休むが、断らずに飛ばされることを保証する (#2604)。"""

    @pytest.mark.parametrize("who", [Actor(), Target()], ids=["actor", "target"])
    @pytest.mark.parametrize("which", range(4), ids=_FURTHER_IDS)
    def test_further_effect_on_the_fallen_is_skipped_and_the_rest_happens(self, who: Subject, which: int) -> None:
        """痛手で倒れた人 (行った本人でも相手でも) に続く体への効果は何も変えず、イベントは倒れたことで終わり、後ろの「りんごを与える」は当たる。"""
        person = who.person_in(_ALICE_ACTS_ON_BOB)
        world = _world()

        events = _apply(world, _fells(who), _further_body_effects(who)[which], GiveItemEffect(who, _APPLE, Count(1)))

        about_the_body = [event for event in events if isinstance(event, PersonVitalsEvent)]
        assert [type(event) for event in about_the_body] == [PersonDamagedEvent, PersonFellEvent]
        assert isinstance(_life_of(world, person), Down)
        assert _hp_of(world, person) == 0
        assert _apples_of(world, person) == 1

    @pytest.mark.parametrize("which", range(4), ids=_FURTHER_IDS)
    def test_further_effect_on_the_killed_is_skipped(self, which: int) -> None:
        """kill で死んだ人に続く体への効果は何も変えず、イベントは死んだことで終わる。"""
        world = _world()

        events = _apply(world, KillEffect(Target()), _further_body_effects(Target())[which])

        assert [type(event) for event in events if isinstance(event, (PersonDiedEvent, PersonFellEvent))] == [
            PersonDiedEvent
        ]
        assert _life_of(world, BOB) == Dead(died_at=_NOW)

    def test_only_the_fallen_is_skipped(self) -> None:
        """Bob が途中で倒れたあと、Bob と Alice に 3 の痛手を与えると、Bob の分だけが飛び、Alice の HP は 7 になる。"""
        world = _world()

        _apply(world, _fells(Target()), DamageEffect(Target(), Damage(3)), DamageEffect(Actor(), Damage(3)))

        assert (_hp_of(world, ALICE), _hp_of(world, BOB)) == (7, 0)

    def test_effects_in_a_branch_are_skipped_too(self) -> None:
        """倒れる痛手が条件の枝の中にあり、回復が枝の外にあっても、回復は飛ばされる。"""
        world = _world()

        _apply(world, ConditionalEffect(FixedTruth(True), _fells(Target()), NoEffect()), _heals(Target()))

        assert isinstance(_life_of(world, BOB), Down)


class TestKillAfterFalling:
    """1 つの効果の途中で倒れた人への kill が、その場で死なせ、結末まで追いつかせることを保証する (#2604)。"""

    def test_person_who_fell_midway_dies_with_death_as_outcome(self) -> None:
        """痛手で倒れた Bob に kill が続くと、Bob は Dead になり、結末は Died に決まり、倒れたイベント、死んだイベントの順に出る。"""
        world = _world()

        events = _apply(world, _fells(Target()), KillEffect(Target()))

        assert [type(event) for event in events if isinstance(event, (PersonDiedEvent, PersonFellEvent))] == [
            PersonFellEvent,
            PersonDiedEvent,
        ]
        assert _life_of(world, BOB) == Dead(died_at=_NOW)
        assert world.facts().outcomes().outcome_of(BOB) == Died()

    def test_second_kill_does_nothing(self) -> None:
        """kill が 2 度続いても断られず、死んだイベントは 1 件だけ出る。"""
        world = _world()

        events = _apply(world, KillEffect(Target()), KillEffect(Target()))

        assert len([event for event in events if isinstance(event, PersonDiedEvent)]) == 1


class TestPeopleDownFromBefore:
    """効果の始まる前から倒れていた人への効果が、今までどおり断られることを保証する (D2556)。"""

    @pytest.mark.parametrize(
        "effect",
        [*_further_body_effects(Target()), KillEffect(Target())],
        ids=[*_FURTHER_IDS, "kill"],
    )
    def test_effect_on_a_person_already_down_is_refused(self, effect: Effect) -> None:
        """前から倒れている Bob への効果は PersonNotAliveException で断られる。"""
        with pytest.raises(PersonNotAliveException):
            _apply(_world(bob=_already_down(BOB)), effect)

    def test_fall_of_another_person_midway_does_not_count(self) -> None:
        """同じ効果の途中で Alice が倒れても、前から倒れていた Bob への回復は断られる。"""
        with pytest.raises(PersonNotAliveException):
            _apply(_world(bob=_already_down(BOB)), _fells(Actor()), _heals(Target()))

    def test_person_felled_by_an_earlier_effect_counts_as_down_from_before(self) -> None:
        """前の 1 つの効果で倒れた Bob への、次の 1 つの効果の回復は、同じ確定の中でも断られる。"""
        world = _world()
        _apply(world, _fells(Target()))

        with pytest.raises(PersonNotAliveException):
            _apply(world, _heals(Target()))


class TestReviveMidway:
    """1 つの効果の途中に revive が入っても、効果が書いた順に当たることを保証する (#2604)。"""

    def test_revived_person_takes_the_effects_that_follow(self) -> None:
        """痛手で倒れる → HP の 5 割で起こす → 3 回復、の順に当たり、Bob は HP 8 で起きている。"""
        world = _world()

        _apply(world, _fells(Target()), ReviveEffect(Target(), Rate(0.5)), _heals(Target()))

        assert (_life_of(world, BOB), _hp_of(world, BOB)) == (Alive(), 8)

    def test_person_down_from_before_who_is_revived_and_falls_again_fell_midway(self) -> None:
        """前から Alice に倒されていた Bob を起こし、同じ tick に同じ理由でまた倒れさせると、生死の値は始めと等しくなるが、途中で倒れた人なので、続く回復は断られずに飛ばされる。"""
        before = _already_down(BOB)
        world = _world(bob=before)

        _apply(world, ReviveEffect(Target(), Rate(0.5)), _fells(Target()), _heals(Target()))

        assert _life_of(world, BOB) == before.life_state() == Down(fell_at=_NOW, cause=StruckByPerson(ALICE))
        assert _hp_of(world, BOB) == 0


class TestForEveryone:
    """for_everyone の中と後ろで、途中で倒れたことが 1 人ずつ正しく数えられることを保証する (#2604)。"""

    def test_those_who_fell_inside_are_skipped_inside_and_after(self) -> None:
        """Alice と Bob を倒してりんごを与え、後ろで Bob を回復しても、2 人の分は巻き戻らず、りんごを持ったまま倒れている。"""
        world = _world()
        each = EachPerson()

        _apply(
            world,
            ForEveryoneEffect(
                _ALICE_AND_BOB, SequenceEffect((_fells(each), _heals(each), GiveItemEffect(each, _APPLE, Count(1))))
            ),
            _heals(Target()),
        )

        for person in (ALICE, BOB):
            assert isinstance(_life_of(world, person), Down)
            assert _apples_of(world, person) == 1
        assert _hp_of(world, CAROL) == 10

    @pytest.mark.parametrize(
        "between",
        [NoEffect(), ForEveryoneEffect(PeopleSelection(EachPersonIsOneOf(frozenset({CAROL}))), _fells(EachPerson()))],
        ids=["flat", "with_inner_for_everyone"],
    )
    def test_falling_is_forgotten_when_that_persons_share_is_rolled_back(self, between: Effect) -> None:
        """前から倒れている Bob の分 (起こす → 倒れる → 持たない縄を取る) が巻き戻ると、途中で倒れたことも戻り、前から倒れていた人として、後ろの回復は断られる。倒れたあとに内側の for_everyone が確定していても同じ。"""
        each = EachPerson()
        rolled_back = ForEveryoneEffect(
            PeopleSelection(EachPersonIsOneOf(frozenset({BOB}))),
            SequenceEffect(
                (ReviveEffect(each, Rate(0.5)), _fells(each), between, TakeItemEffect(each, _ROPE, Count(1)))
            ),
        )

        with pytest.raises(PersonNotAliveException):
            _apply(_world(bob=_already_down(BOB)), rolled_back, _heals(Target()))

    def test_one_persons_rollback_does_not_touch_the_fall_of_another(self) -> None:
        """Alice の分が確定し Bob の分だけが巻き戻ると、Alice は途中で倒れた人のまま回復を飛ばされ、Bob は起きたまま痛手 3 を受ける。"""
        world = _world()
        GiveItemEffect(Actor(), _ROPE, Count(1)).apply(world.facts(), world.aggregates(), _ALICE_ACTS_ON_BOB)
        each = EachPerson()

        _apply(
            world,
            ForEveryoneEffect(_ALICE_AND_BOB, SequenceEffect((_fells(each), TakeItemEffect(each, _ROPE, Count(1))))),
            _heals(Actor()),
            DamageEffect(Target(), Damage(3)),
        )

        assert (_hp_of(world, ALICE), _hp_of(world, BOB)) == (0, 7)


class TestBeginningNotMarked:
    """for_one_effect で始まりを区切らずに体への効果を当てると、断りではない例外で止まることを保証する (#2604)。"""

    @pytest.mark.parametrize(
        "effect", [*_further_body_effects(Target()), KillEffect(Target())], ids=[*_FURTHER_IDS, "kill"]
    )
    def test_body_effect_stops_even_when_no_one_is_down(self, effect: Effect) -> None:
        """誰も倒れていなくても EffectBeginningNotMarkedException が上がるので、人が倒れる場面を待たずに区切り忘れが見つかる。世界の断り (WorldRefusal) ではない。"""
        world = _world()

        with pytest.raises(EffectBeginningNotMarkedException) as stopped:
            effect.apply(world.facts(), world.aggregates(), _ALICE_ACTS_ON_BOB)

        assert not isinstance(stopped.value, WorldRefusal)
