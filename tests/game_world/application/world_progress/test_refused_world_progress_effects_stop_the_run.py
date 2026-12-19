from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TypeVar

import pytest

from ai_rpg_world.experiment.infrastructure.game_world_play import _register_world_reactions
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.cast_ballot import CastBallot, CastBallotCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.action.built_in_attempts import GroupDecisionBallotAttempt
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration
from ai_rpg_world.game_world.domain.effect.combined_effects import SequenceEffect
from ai_rpg_world.game_world.domain.effect.flag_effects import RaiseFlagEffect
from ai_rpg_world.game_world.domain.effect.world_progress_effects import StartGroupDecisionEffect
from ai_rpg_world.game_world.domain.exception.world_progress_exception import WorldProgressEffectRefusedException
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, FlagId, PersonId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.world_progress import VoteFor
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START, everyone_votes_on
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_design_for_tests import character, compose_world, group_decision, nouns, spot

WORLD = WorldId("refused_world")
AKI = PersonId("aki")
HARU = PersonId("haru")
NATSU = PersonId("natsu")
EVERYONE = frozenset({AKI, HARU, NATSU})
EXILE = group_decision("exile")
EXILED = FlagDeclaration(FlagId("natsu_exiled"), initially_raised=False)
_RESTART_EXILE = StartGroupDecisionEffect(
    EXILE,
    voters=PeopleSelection(where=AlwaysHolds()),
    choices=PeopleSelection(where=AlwaysHolds()),
    notice=ANONYMOUS_START,
)
_REFUSED_WHEN_DECIDED = SequenceEffect(steps=(RaiseFlagEffect(EXILED), _RESTART_EXILE, _RESTART_EXILE))

_Answer = TypeVar("_Answer")


class _WorldWhoseVoteResultIsRefused:
    """追放の投票の when_decided が、旗を立てたあと同じ投票を 2 度始め、2 度目が開いている投票として断られる世界。配線は run と同じ。"""

    def __init__(self) -> None:
        self.design = compose_world(
            nouns(
                spots=[spot("square")],
                characters=[character(person.value, "square") for person in (AKI, HARU, NATSU)],
                group_decisions=[EXILE],
                flags=[EXILED],
            ),
            group_decision_rules=[replace(everyone_votes_on(EXILE), when_decided=_REFUSED_WHEN_DECIDED)],
        )
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=WORLD,
            scenario="refused_world",
            scenario_hash="refused_world",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=WORLD, design=self.design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(self.store, distributor)
        _register_world_reactions(distributor, self.scope, self.design)

    def open_exile_vote(self, voters: frozenset[PersonId]) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .group_decision(EXILE)
                .start(voters, EVERYONE, NoActingPerson(), frozenset(), ANONYMOUS_START)
            )
        )

    def cast_directly(self, voter: PersonId) -> None:
        self.scope.run(lambda session: session.aggregates().group_decision(EXILE).cast(voter, VoteFor(NATSU)))

    def fall(self, person: PersonId) -> None:
        def work(session: WorldSession) -> None:
            vitals = session.aggregates().vitals(person)
            vitals.take_damage(Damage(vitals.memento().hp.current), WorldTick(0), WorldHappening())

        self.scope.run(work)

    def read(self, question: Callable[[WorldSession], _Answer]) -> _Answer:
        session = self.store.session()
        try:
            return question(session)
        finally:
            session.roll_back()

    def exile_is_open(self) -> bool:
        return self.read(lambda session: session.aggregates().group_decision(EXILE).is_open())

    def exiled_flag_raised(self) -> bool:
        return self.read(lambda session: session.facts().flags().is_raised(EXILED))


class TestRefusedWorldProgressEffectsStopTheRun:
    """投票の結果の効果が世界に断られたら、どの確定でも断りではない例外で止まり、その確定を巻き戻す挙動を保証する (#2534)。直す前は、ハンドラの断りとして数えられ、run は続いていた。"""

    def test_refused_result_of_a_vote_closed_by_a_ballot_stops_and_rolls_back_the_ballot(self) -> None:
        """アキとハルが投票する追放の投票で、アキが入れたあとハルが行為として入れて票が締まり、when_decided が断られると、断りではない WorldProgressEffectRefusedException が上がり、文に投票の ID・when_decided・断りの理由が出る。ハルの票ごと巻き戻り、投票は開いたまま、旗は立たない。"""
        world = _WorldWhoseVoteResultIsRefused()
        world.open_exile_vote(frozenset({AKI, HARU}))
        world.cast_directly(AKI)
        cast_ballot = CastBallot(CarryOutAction(world.scope, world.design))

        with pytest.raises(WorldProgressEffectRefusedException) as stopped:
            cast_ballot(CastBallotCommand(GroupDecisionBallotAttempt(HARU, EXILE, VoteFor(NATSU))))

        assert "when_decided of group decision exile was refused" in str(stopped.value)
        assert "GROUP_DECISION" in str(stopped.value)
        assert (world.exile_is_open(), world.exiled_flag_raised()) == (True, False)

    def test_refused_result_of_a_vote_closed_by_a_fall_stops_and_rolls_back_the_withdrawal(self) -> None:
        """アキとハルがナツに入れ、ナツだけがまだ入れていないときにナツが倒れ、外す確定で票が締まって when_decided が断られると、WorldProgressEffectRefusedException が上がる。外す確定は巻き戻り、投票は開いたまま、旗は立たない。"""
        world = _WorldWhoseVoteResultIsRefused()
        world.open_exile_vote(EVERYONE)
        world.cast_directly(AKI)
        world.cast_directly(HARU)

        with pytest.raises(WorldProgressEffectRefusedException, match="when_decided of group decision exile"):
            world.fall(NATSU)

        assert (world.exile_is_open(), world.exiled_flag_raised()) == (True, False)

    def test_refused_result_of_a_vote_closed_as_time_passes_stops_and_rolls_back_the_time_passage(self) -> None:
        """倒れたナツが投票する人に入ったまま追放の投票が開き、アキとハルがナツに入れたあと時間が進んで、ナツが投票する人から外れて票が締まり when_decided が断られると、WorldProgressEffectRefusedException が上がる。時間の経過ごと巻き戻り、時計は進まず、投票は開いたまま、旗は立たない。"""
        world = _WorldWhoseVoteResultIsRefused()
        world.fall(NATSU)
        world.open_exile_vote(EVERYONE)
        world.cast_directly(AKI)
        world.cast_directly(HARU)
        before = world.read(lambda session: session.facts().now())

        with pytest.raises(WorldProgressEffectRefusedException, match="when_decided of group decision exile"):
            AcceptWorldTimePassage(world.scope, world.design)(AcceptWorldTimePassageCommand())

        assert (
            world.read(lambda session: session.facts().now()),
            world.exile_is_open(),
            world.exiled_flag_raised(),
        ) == (
            before,
            True,
            False,
        )
