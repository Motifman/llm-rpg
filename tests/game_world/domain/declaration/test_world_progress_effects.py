from __future__ import annotations

from collections.abc import Callable

import pytest

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import (
    GroupDecisionResult,
    GroupDecisionUnresolved,
    Trigger,
    WorldStageChanged,
)
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.subject import NamedPerson
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration, WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.verb import GroupDecisionRulesDeclaration, WorldStageEffectsDeclaration
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.body_effects import DamageEffect, HealEffect
from ai_rpg_world.game_world.domain.effect.combined_effects import NoEffect, SequenceEffect
from ai_rpg_world.game_world.domain.effect.effect import Effect
from ai_rpg_world.game_world.domain.effect.flag_effects import LowerFlagEffect, RaiseFlagEffect
from ai_rpg_world.game_world.domain.effect.world_progress_effects import EnterWorldStageEffect, StartGroupDecisionEffect
from ai_rpg_world.game_world.domain.exception.world_progress_exception import (
    WorldProgressEffectRefusedException,
    WorldProgressEffectsDidNotSettleException,
)
from ai_rpg_world.game_world.domain.person.person_outcomes import PersonOutcomes
from ai_rpg_world.game_world.domain.value_object import Damage, FlagId, HealAmount, PersonId, WorldStageId
from ai_rpg_world.game_world.domain.whereabouts import Whereabouts
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody
from ai_rpg_world.game_world.domain.world_progress import GroupDecision, VoteFor, WorldClock, WorldStage
from ai_rpg_world.game_world.domain.world_records import WorldFlagRaisedEvent, WorldFlags
from tests.game_world.application.world_for_handler_tests import NOW, WORLD, WiredWorld, healthy
from tests.game_world.support.verb_declarations_for_tests import (
    DECIDED_ANNOUNCEMENT,
    UNDECIDED_ANNOUNCEMENT,
)
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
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
NATSU = PersonId("natsu")
EXILE = group_decision("exile")
NIGHT = world_stage("night")
DAWN = world_stage("dawn")
NOON = world_stage("noon")
EXILED = FlagDeclaration(FlagId("someone_exiled"), initially_raised=False)
STALLED = FlagDeclaration(FlagId("vote_stalled"), initially_raised=False)
LAMPS_OUT = FlagDeclaration(FlagId("lamps_out"), initially_raised=False)
ROOSTER = FlagDeclaration(FlagId("rooster_crowed"), initially_raised=False)
BELL = FlagDeclaration(FlagId("noon_bell"), initially_raised=False)


class _RaisedBy:
    def __init__(self) -> None:
        self.triggers: list[Trigger] = []

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.triggers += [event.trigger for event in events if isinstance(event, WorldFlagRaisedEvent)]


def _stage_effects(stage: WorldStageDeclaration, *, entered: Effect, left: Effect) -> WorldStageEffectsDeclaration:
    return WorldStageEffectsDeclaration(stage=stage, when_entered=entered, when_left=left)


def _world(
    *,
    when_decided: Effect = NoEffect(),
    when_undecided: Effect = NoEffect(),
    night_left: Effect = NoEffect(),
    dawn_entered: Effect = NoEffect(),
    dawn_left: Effect = NoEffect(),
    noon_entered: Effect = NoEffect(),
) -> tuple[WiredWorld, WorldDesign, _RaisedBy]:
    design = compose_world(
        nouns(
            flags=[EXILED, STALLED, LAMPS_OUT, ROOSTER, BELL],
            spots=[spot("square")],
            characters=[character(person.value, "square") for person in (AKI, HARU, NATSU)],
            group_decisions=[EXILE],
            world_stages=[NIGHT, DAWN, NOON],
        ),
        group_decision_rules=[
            GroupDecisionRulesDeclaration(
                decision=EXILE,
                voters=PeopleSelection(where=AlwaysHolds()),
                choices=PeopleSelection(where=AlwaysHolds()),
                when_decided=when_decided,
                when_undecided=when_undecided,
                decided_announcement=DECIDED_ANNOUNCEMENT,
                undecided_announcement=UNDECIDED_ANNOUNCEMENT,
            )
        ],
        world_stage_effects=[
            _stage_effects(NIGHT, entered=NoEffect(), left=night_left),
            _stage_effects(DAWN, entered=dawn_entered, left=dawn_left),
            _stage_effects(NOON, entered=noon_entered, left=NoEffect()),
        ],
        initial_stage=NIGHT,
    )
    exile = GroupDecision.not_started(EXILE)
    exile.start(frozenset({AKI, HARU}), frozenset({AKI, HARU, NATSU}))
    exile.cast(AKI, VoteFor(NATSU))
    whereabouts = Whereabouts.start(WORLD)
    for person in (AKI, HARU, NATSU):
        whereabouts.place(PersonBody(person), spot("square"))
    world = WiredWorld(
        design,
        whereabouts,
        PersonOutcomes.start(WORLD, (AKI, HARU, NATSU)),
        exile,
        WorldClock.start(WORLD),
        WorldFlags.start(WORLD),
        WorldStage.from_initial_stage(WORLD, NIGHT, NOW),
        *(healthy(person) for person in (AKI, HARU, NATSU)),
    )
    raised_by = _RaisedBy()
    world.distributor.register_receiver(raised_by)
    return world, design, raised_by


def _then_take_effect(design: WorldDesign, change: Callable[[WorldSession], None]) -> Callable[[WorldSession], None]:
    def work(session: WorldSession) -> None:
        change(session)
        design.take_effect_of_world_progress(session.facts(), session.aggregates())

    return work


def _haru_votes_for(person: PersonId) -> Callable[[WorldSession], None]:
    return lambda session: session.aggregates().group_decision(EXILE).cast(HARU, VoteFor(person))


def _stages_enter(*stages: WorldStageDeclaration) -> Callable[[WorldSession], None]:
    def work(session: WorldSession) -> None:
        for stage in stages:
            session.aggregates().world_stage().enter(stage, NOW)

    return work


def _fell_then_heal_then(person: PersonId, last: Effect) -> Effect:
    who = NamedPerson(character(person.value, "square"))
    return SequenceEffect((DamageEffect(who, Damage(1000)), HealEffect(who, HealAmount(5)), last))


def _can_act(person: PersonId) -> Callable[[WorldSession], bool]:
    return lambda session: session.aggregates().vitals(person).can_act()


def _raised(flag: FlagDeclaration) -> Callable[[WorldSession], bool]:
    return lambda session: session.facts().flags().is_raised(flag)


class TestResultsOfGroupDecisionsTakeEffect:
    """WorldDesign.take_effect_of_world_progress が、締まった投票の結果の効果を、選ばれた人をきっかけに当てることを保証する。"""

    def test_reached_decision_applies_when_decided_with_the_chosen_person(self) -> None:
        """アキに続いてハルもナツに入れて決まり、同じ確定で当てると、追放の旗だけが立ち、そのきっかけはナツを選んだ GroupDecisionResult。"""
        world, design, raised_by = _world(when_decided=RaiseFlagEffect(EXILED), when_undecided=RaiseFlagEffect(STALLED))

        world.scope.run(_then_take_effect(design, _haru_votes_for(NATSU)))

        assert (world.read(_raised(EXILED)), world.read(_raised(STALLED))) == (True, False)
        assert raised_by.triggers == [GroupDecisionResult(EXILE, chosen=NATSU)]

    def test_unresolved_decision_applies_when_undecided(self) -> None:
        """アキがナツに、ハルがアキに入れて同数で決まらず、同じ確定で当てると、決まらなかった旗だけが立ち、そのきっかけは GroupDecisionUnresolved。"""
        world, design, raised_by = _world(when_decided=RaiseFlagEffect(EXILED), when_undecided=RaiseFlagEffect(STALLED))
        world.scope.run(_then_take_effect(design, _haru_votes_for(AKI)))

        assert (world.read(_raised(EXILED)), world.read(_raised(STALLED))) == (False, True)
        assert raised_by.triggers == [GroupDecisionUnresolved(EXILE)]

    def test_result_takes_effect_only_once(self) -> None:
        """決まった結果を当てて追放の旗が立った確定のあと、旗を下ろしてからもう一度当てようとしても、when_decided は当たらず旗は下りたまま。"""
        world, design, _ = _world(when_decided=RaiseFlagEffect(EXILED))
        world.scope.run(_then_take_effect(design, _haru_votes_for(NATSU)))

        world.scope.run(
            _then_take_effect(
                design,
                lambda session: LowerFlagEffect(EXILED).apply(
                    session.facts(), session.aggregates(), GroupDecisionUnresolved(EXILE)
                ),
            )
        )

        assert world.read(_raised(EXILED)) is False

    def test_refused_effect_stops_with_an_exception_that_is_not_a_refusal_and_keeps_nothing(self) -> None:
        """when_decided が追放の旗を立ててから同じ投票を 2 度始めて、2 度目が開いている投票として断られると、断りではない WorldProgressEffectRefusedException で止まり、文に投票の ID・when_decided・断りのエラーコードが出る。ハルの票も追放の旗も残らず、投票は開いたまま。"""
        restart_exile = StartGroupDecisionEffect(
            EXILE,
            voters=PeopleSelection(where=AlwaysHolds()),
            choices=PeopleSelection(where=AlwaysHolds()),
        )
        world, design, _ = _world(
            when_decided=SequenceEffect(steps=(RaiseFlagEffect(EXILED), restart_exile, restart_exile))
        )

        with pytest.raises(
            WorldProgressEffectRefusedException, match="when_decided of group decision exile was refused: GAME_WORLD"
        ):
            world.scope.run(_then_take_effect(design, _haru_votes_for(NATSU)))

        assert (world.read(_raised(EXILED)), world.read(lambda s: s.aggregates().group_decision(EXILE).is_open())) == (
            False,
            True,
        )

    def test_body_effects_after_the_chosen_person_falls_midway_are_skipped(self) -> None:
        """when_decided が選ばれたナツを痛手で倒し、続けてナツを回復してから追放の旗を立てると、回復は飛ばされ、止まらずに旗が立つ (#2604)。"""
        world, design, _ = _world(when_decided=_fell_then_heal_then(NATSU, RaiseFlagEffect(EXILED)))

        world.scope.run(_then_take_effect(design, _haru_votes_for(NATSU)))

        assert (world.read(_can_act(NATSU)), world.read(_raised(EXILED))) == (False, True)


class TestWorldStageChangesTakeEffect:
    """WorldDesign.take_effect_of_world_progress が、段階が変わったとき、出る段階と入る段階の効果を変わった順に当てることを保証する。"""

    def test_effects_of_leaving_and_entering_both_apply(self) -> None:
        """夜から夜明けに変わって当てると、夜を出る効果で灯の旗が立ち、夜明けに入る効果で鶏の旗が立つ。"""
        world, design, _ = _world(night_left=RaiseFlagEffect(LAMPS_OUT), dawn_entered=RaiseFlagEffect(ROOSTER))

        world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

        assert (world.read(_raised(LAMPS_OUT)), world.read(_raised(ROOSTER))) == (True, True)

    def test_entering_effect_applies_after_leaving_effect(self) -> None:
        """夜を出る効果が灯の旗を立て、夜明けに入る効果がそれを下ろすと、当てたあと灯の旗は下りている。"""
        world, design, _ = _world(night_left=RaiseFlagEffect(LAMPS_OUT), dawn_entered=LowerFlagEffect(LAMPS_OUT))

        world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

        assert world.read(_raised(LAMPS_OUT)) is False

    def test_effects_receive_the_stage_change_as_trigger(self) -> None:
        """夜から夜明けに変わって当てて立った旗のイベントは、きっかけとして夜から夜明けへの WorldStageChanged を持つ。"""
        world, design, raised_by = _world(night_left=RaiseFlagEffect(LAMPS_OUT))

        world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

        assert raised_by.triggers == [
            WorldStageChanged(before=WorldStageId("night"), after=WorldStageId("dawn"), at=NOW)
        ]

    def test_body_effects_after_a_person_falls_midway_are_skipped(self) -> None:
        """夜明けに入る効果がアキを痛手で倒し、続けて回復してから鶏の旗を立てると、回復は飛ばされ、止まらずに旗が立つ (#2604)。"""
        world, design, _ = _world(dawn_entered=_fell_then_heal_then(AKI, RaiseFlagEffect(ROOSTER)))

        world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

        assert (world.read(_can_act(AKI)), world.read(_raised(ROOSTER))) == (False, True)

    def test_two_changes_before_taking_effect_apply_in_the_order_they_happened(self) -> None:
        """夜から夜明け、夜明けから昼へと続けて変わってから当てると、夜を出る・夜明けに入る・夜明けを出る・昼に入るの順に効果のきっかけが並ぶ。"""
        world, design, raised_by = _world(
            night_left=RaiseFlagEffect(LAMPS_OUT),
            dawn_entered=RaiseFlagEffect(ROOSTER),
            dawn_left=LowerFlagEffect(ROOSTER),
            noon_entered=RaiseFlagEffect(BELL),
        )

        world.scope.run(_then_take_effect(design, _stages_enter(DAWN, NOON)))

        night, dawn, noon = WorldStageId("night"), WorldStageId("dawn"), WorldStageId("noon")
        assert raised_by.triggers == [
            WorldStageChanged(before=night, after=dawn, at=NOW),
            WorldStageChanged(before=night, after=dawn, at=NOW),
            WorldStageChanged(before=dawn, after=noon, at=NOW),
        ]
        assert (world.read(_raised(ROOSTER)), world.read(_raised(BELL))) == (False, True)

    def test_stage_entered_by_a_result_takes_effect_in_the_same_call(self) -> None:
        """when_decided が夜明けに入れると、同じ呼び出しのうちに夜を出る効果と夜明けに入る効果まで当たる。"""
        world, design, _ = _world(
            when_decided=EnterWorldStageEffect(DAWN),
            night_left=RaiseFlagEffect(LAMPS_OUT),
            dawn_entered=RaiseFlagEffect(ROOSTER),
        )

        world.scope.run(_then_take_effect(design, _haru_votes_for(NATSU)))

        assert (world.read(_raised(LAMPS_OUT)), world.read(_raised(ROOSTER))) == (True, True)

    def test_stages_that_keep_entering_each_other_stop_with_an_exception(self) -> None:
        """夜明けに入ると昼に、昼に入ると夜明けに入る世界で夜明けに入ると、当て終わらず WorldProgressEffectsDidNotSettleException で止まる。"""
        world, design, _ = _world(dawn_entered=EnterWorldStageEffect(NOON), noon_entered=EnterWorldStageEffect(DAWN))

        with pytest.raises(WorldProgressEffectsDidNotSettleException):
            world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

    @pytest.mark.parametrize(
        ("refused", "named"),
        [
            ("night_left", "when_left of world stage night"),
            ("dawn_entered", "when_entered of world stage dawn"),
        ],
    )
    def test_refused_stage_effect_stops_naming_the_stage_and_the_effect(self, refused: str, named: str) -> None:
        """夜を出る効果か夜明けに入る効果が、開いている追放の投票をもう一度始めて断られると、WorldProgressEffectRefusedException で止まり、文にどの段階のどの効果が断られたかが出て、段階は夜のまま。"""
        restart_exile = StartGroupDecisionEffect(
            EXILE,
            voters=PeopleSelection(where=AlwaysHolds()),
            choices=PeopleSelection(where=AlwaysHolds()),
        )
        world, design, _ = _world(**{refused: restart_exile})

        with pytest.raises(WorldProgressEffectRefusedException, match=f"{named} was refused: GAME_WORLD"):
            world.scope.run(_then_take_effect(design, _stages_enter(DAWN)))

        assert world.read(lambda session: session.aggregates().world_stage().memento().current) == NIGHT.stage_id

    def test_nothing_to_take_effect_applies_nothing(self) -> None:
        """票も段階も変わっていない確定で当てようとすると、when_decided も夜を出る効果も当たらず、旗は 1 つも立たない。"""
        world, design, raised_by = _world(when_decided=RaiseFlagEffect(EXILED), night_left=RaiseFlagEffect(LAMPS_OUT))

        world.scope.run(_then_take_effect(design, lambda session: None))

        assert raised_by.triggers == []
