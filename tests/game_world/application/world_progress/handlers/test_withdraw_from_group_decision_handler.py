from __future__ import annotations

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.world_progress.handlers.withdraw_from_group_decision_handler import (
    WithdrawFromGroupDecisionHandler,
)
from ai_rpg_world.game_world.application.world_progress.withdraw_from_group_decisions import (
    WithdrawFromGroupDecisions,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.person import PersonFellEvent
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.domain.world_progress import (
    Ballot,
    GroupDecision,
    GroupDecisionMemento,
    GroupDecisionReachedEvent,
    VoteFor,
)
from tests.game_world.application.world_for_handler_tests import WiredWorld, falls, healthy
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START, everyone_votes_on
from tests.game_world.support.world_design_for_tests import character, compose_world, group_decision, nouns, spot

AKI = PersonId("aki")
HARU = PersonId("haru")
NATSU = PersonId("natsu")
EVERYONE = frozenset({AKI, HARU, NATSU})
EXILE = group_decision("exile")


class _Reached:
    def __init__(self) -> None:
        self.chosen: list[PersonId] = []
        self.batches = 0

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.batches += 1
        self.chosen += [event.chosen for event in events if isinstance(event, GroupDecisionReachedEvent)]


def _world_where_votes_were_cast_for_natsu(*, by: tuple[PersonId, ...] = (AKI, HARU)) -> tuple[WiredWorld, _Reached]:
    design = compose_world(
        nouns(
            spots=[spot("square")],
            characters=[character(person.value, "square") for person in (AKI, HARU, NATSU)],
            group_decisions=[EXILE],
        ),
        group_decision_rules=[everyone_votes_on(EXILE)],
    )
    decision = GroupDecision.not_started(EXILE)
    decision.start(EVERYONE, EVERYONE, NoActingPerson(), ANONYMOUS_START)
    for voter in by:
        decision.cast(voter, VoteFor(NATSU))
    world = WiredWorld(design, decision, healthy(AKI), healthy(HARU), healthy(NATSU))
    handler = WithdrawFromGroupDecisionHandler(WithdrawFromGroupDecisions(world.scope))
    world.distributor.register_handler(PersonFellEvent, handler)
    reached = _Reached()
    world.distributor.register_receiver(reached)
    return world, reached


def _exile(session: WorldSession) -> GroupDecisionMemento:
    return session.aggregates().group_decision(EXILE).memento()


class TestWithdrawFromGroupDecisionHandler:
    """倒れた人を、開いている集団の決定の投票する人から外し、選ばれる人には残す挙動を保証する。死んだ人を外すのは時間の経過の中 (D2527)。"""

    def test_person_who_fell_before_others_cast_leaves_voters_and_the_vote_stays_open(self) -> None:
        """アキだけがナツに入れ、ハルとナツがまだ入れていないときに、ナツが倒れるだけだと、ナツは投票する人から外れて選ばれる人に残り、ハルの票を待って投票は開いたまま。"""
        world, reached = _world_where_votes_were_cast_for_natsu(by=(AKI,))

        world.scope.run(falls(NATSU))

        exile = world.read(_exile)
        assert reached.chosen == []
        assert (exile.open, exile.ballots, exile.voters, exile.choices) == (
            True,
            frozenset({Ballot(AKI, VoteFor(NATSU))}),
            frozenset({AKI, HARU}),
            EVERYONE,
        )

    def test_person_who_fell_leaves_voters_and_stays_a_choice(self) -> None:
        """アキとハルがナツに入れ、ナツだけがまだ入れていないときに、ナツが倒れるだけだと、ナツは投票する人から外れ、残りの票でナツが選ばれる。"""
        world, reached = _world_where_votes_were_cast_for_natsu()

        world.scope.run(falls(NATSU))

        assert reached.chosen == [NATSU]
