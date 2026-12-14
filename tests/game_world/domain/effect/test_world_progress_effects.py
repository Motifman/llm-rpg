from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.action.built_in_attempts import WaitAttempt
from ai_rpg_world.game_world.domain.action.trigger import HappeningFired
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.declaration.progress import GroupDecisionDeclaration, WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.world_stage_declaration import AllActionsAllowed
from ai_rpg_world.game_world.domain.declaration.time_and_weather import NoDayNight
from ai_rpg_world.game_world.domain.declaration.verb import HappeningDeclaration, NoNotice
from ai_rpg_world.game_world.domain.design_flaw.design_location import DesignLocation
from ai_rpg_world.game_world.domain.effect.group_decision_start_notice import (
    GroupDecisionStartNotice,
    NoAnnouncementWithoutCaller,
)
from ai_rpg_world.game_world.domain.effect.world_progress_effects import (
    CloseGroupDecisionEffect,
    EnterWorldStageEffect,
    StartGroupDecisionEffect,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    GroupDecisionId,
    WorldStageId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.world_progress import GroupDecisionStartedEvent, WorldStage
from tests.game_world.domain.effect._builders import ALICE, BOB, CAROL, WORLD, EachPersonIsOneOf, FixedTruth
from tests.game_world.support.declarations_for_tests import HappeningForTests
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START, everyone_votes_on
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_design_for_tests import flaws_of_composing, nouns
from tests.game_world.support.world_in_memory import world_in_memory

_DUSK = HappeningFired(HappeningForTests(HappeningId("dusk")))
_EXILE_VOTE = GroupDecisionDeclaration(
    decision_id=GroupDecisionId("exile_vote"),
    name=DisplayName("追放の投票"),
    abstain_allowed=True,
    reveals_ballots=False,
)


def _stage(name: str) -> WorldStageDeclaration:
    return WorldStageDeclaration(
        stage_id=WorldStageId(name),
        allowed_actions=AllActionsAllowed(),
    )


_DAY = _stage("day")
_NIGHT = _stage("night")


def _world() -> WorldSession:
    return world_in_memory(
        world=WORLD,
        people=(ALICE, BOB, CAROL),
        group_decisions=(_EXILE_VOTE,),
        world_stage=WorldStage.from_initial_stage(WORLD, _DAY, WorldTick(0)),
        stage_declarations=(_DAY, _NIGHT),
    )


class TestEnterWorldStageEffect:
    """EnterWorldStageEffect が、今の tick に世界の段階を移すことを保証する。"""

    def test_enters_stage_now(self) -> None:
        """tick 2 に夜へ移すと、世界の段階は夜で、入った tick は 2。"""
        world = _world()
        world.clock().advance(NoDayNight())
        world.clock().advance(NoDayNight())

        EnterWorldStageEffect(_NIGHT).apply(world.facts(), world.aggregates(), _DUSK)

        stage = world.aggregates().world_stage()
        assert stage.current() == _NIGHT.stage_id
        assert stage.entered_at() == WorldTick(2)


class TestStartAndCloseGroupDecisionEffect:
    """集団の決定を始める・締める効果が、規則の選び方で投票する人と候補を選び、GroupDecision に頼むことを保証する。"""

    def test_starts_with_voters_and_choices_selected_by_rules(self) -> None:
        """投票する人を Alice と Bob、候補を Bob と Carol に選ぶ規則で始めると、その顔ぶれで決定が開く。"""
        world = _world()
        start = StartGroupDecisionEffect(
            decision=_EXILE_VOTE,
            voters=PeopleSelection(EachPersonIsOneOf(frozenset({ALICE, BOB}))),
            choices=PeopleSelection(EachPersonIsOneOf(frozenset({BOB, CAROL}))),
            notice=ANONYMOUS_START,
        )

        start.apply(world.facts(), world.aggregates(), _DUSK)

        decision = world.aggregates().group_decision(_EXILE_VOTE)
        assert decision.is_open()
        (started,) = decision.get_events()
        assert isinstance(started, GroupDecisionStartedEvent)
        assert started.voters == frozenset({ALICE, BOB})
        assert started.choices == frozenset({BOB, CAROL})

    def test_remembers_who_started_it_from_the_trigger(self) -> None:
        """Alice が待つ行為の効果の中で始めると、始まりのイベントは Alice を始めた人に持ち、出来事 (夕暮れ) から始めると始めた人を持たない。"""
        started_by = []
        for trigger in (WaitAttempt(ALICE, NoReason()), _DUSK):
            world = _world()
            StartGroupDecisionEffect(
                decision=_EXILE_VOTE,
                voters=PeopleSelection(EachPersonIsOneOf(frozenset({ALICE, BOB}))),
                choices=PeopleSelection(EachPersonIsOneOf(frozenset({BOB}))),
                notice=ANONYMOUS_START,
            ).apply(world.facts(), world.aggregates(), trigger)
            (started,) = world.aggregates().group_decision(_EXILE_VOTE).get_events()
            assert isinstance(started, GroupDecisionStartedEvent)
            started_by.append(started.called_by)

        assert started_by == [ALICE, NoActingPerson()]

    def test_named_start_notice_in_a_happening_is_a_design_flaw(self) -> None:
        """{called_by} だけの始まりの文で会議を始める効果を出来事に書くと、始めた人がいないので、その出来事の効果を場所とする DesignFlaw になる。"""
        start = StartGroupDecisionEffect(
            decision=_EXILE_VOTE,
            voters=PeopleSelection(EachPersonIsOneOf(frozenset({ALICE}))),
            choices=PeopleSelection(EachPersonIsOneOf(frozenset({BOB}))),
            notice=GroupDecisionStartNotice(
                TextWithUnassignedPeople("{called_by}が呼んだ。"), NoAnnouncementWithoutCaller()
            ),
        )
        happening = HappeningDeclaration(
            happening_id=HappeningId("bell"), condition=AlwaysHolds(), effect=start, once=True, notice=NoNotice()
        )

        flaws = flaws_of_composing(
            nouns_=nouns(group_decisions=(_EXILE_VOTE,)),
            group_decision_rules=(everyone_votes_on(_EXILE_VOTE),),
            happenings=(happening,),
        )

        assert [flaw.location for flaw in flaws] == [DesignLocation("happening", "bell", "effect")]

    def test_requires_what_selections_require_outside(self) -> None:
        """要るものは、投票する人と候補の選び方が外に求めるものを合わせたもの (EachPerson は含まない)。"""
        needs_actor = replace(Requirements.nothing(), subjects=frozenset({SubjectKind.ACTOR}))
        start = StartGroupDecisionEffect(
            decision=_EXILE_VOTE,
            voters=PeopleSelection(EachPersonIsOneOf(frozenset({ALICE}))),
            choices=PeopleSelection(FixedTruth(True, needs_actor)),
            notice=ANONYMOUS_START,
        )

        assert start.requirements() == needs_actor

    def test_close_tallies_open_decision(self) -> None:
        """開いている追放の投票を締めると、決定は閉じる。"""
        world = _world()
        world.aggregates().group_decision(_EXILE_VOTE).start(
            frozenset({ALICE}), frozenset({BOB}), NoActingPerson(), frozenset(), ANONYMOUS_START
        )

        CloseGroupDecisionEffect(_EXILE_VOTE).apply(world.facts(), world.aggregates(), _DUSK)

        assert not world.aggregates().group_decision(_EXILE_VOTE).is_open()


class TestWhichDecisionsAreClosed:
    """集団の決定の効果が、どの決定を締めるかを requirements() で答えることを保証する。"""

    def test_close_reports_the_decision_it_closes(self) -> None:
        """CloseGroupDecisionEffect(追放の投票) は、締める決定として追放の投票だけを答える。"""
        assert CloseGroupDecisionEffect(_EXILE_VOTE).requirements().closes_group_decisions == frozenset({_EXILE_VOTE})

    def test_entering_a_stage_closes_nothing(self) -> None:
        """EnterWorldStageEffect は決定を締めない。"""
        assert EnterWorldStageEffect(stage=_NIGHT).requirements().closes_group_decisions == frozenset()
