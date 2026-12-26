from __future__ import annotations

from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
    WorldTimePassed,
)
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.domain.action.action_refusal import PreconditionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.exception.whereabouts_exception import NoRouteToDestinationException
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.oneself import DoingNow, NotDoingAnything, Oneself
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import WorldTick
from ai_rpg_world.game_world.domain.whereabouts import AtSpot, OpenArea, PersonBody, TravelInProgress
from ai_rpg_world.game_world.domain.world_records import ActionAttemptFailedEvent, PersonActedEvent
from tests.game_world.application.action.world_for_action_tests import (
    ADIT,
    ALICE,
    CAGE,
    GALLERY,
    GATE_CLOSED_TEXT,
    LADDER,
    LANDING,
    SHAFT,
    WorldForActions,
)


class TestStartTravelDone:
    """StartTravel が、通れる道で移動を始め、いつ着くかを居場所にだけ持たせることを保証する。"""

    def test_travel_puts_actor_on_the_way_and_notes_it(self) -> None:
        """隣の場所へ移動すると ActionDone が返り、居場所は移動中になり、LatestActions に TRAVEL が残る。"""
        world = WorldForActions()

        reply = world.travel(ALICE, SHAFT)

        assert isinstance(reply, ActionDone)
        facts = world.read().facts()
        location = facts.whereabouts().location_of(PersonBody(ALICE))
        assert isinstance(location, TravelInProgress)
        assert location.route.destination == SHAFT.spot_id
        assert facts.latest_actions().last_done_at(ALICE, ActionKind.TRAVEL) == WorldTick(0)

    def test_travel_leaves_when_to_arrive_to_the_whereabouts_alone(self) -> None:
        """梯子 3 + 横坑 1 の道を歩き始めた人の体 (PersonVitals) は行っている最中にならず、着く時刻 (tick 4) は居場所だけが答える。"""
        world = WorldForActions()

        world.travel(ALICE, ADIT)

        facts = world.read().facts()
        assert not facts.vitals(ALICE).is_busy(facts.now())
        travel = facts.whereabouts().travel_of(PersonBody(ALICE))
        assert travel is not None and travel.arrives_at(facts.now()) == WorldTick(4)

    def test_person_acted_event_holds_the_spot_departed_from(self) -> None:
        """通った移動の PersonActedEvent は、確定した後は移動中でも、出発した場所を at_spot に持つ。"""
        world = WorldForActions()

        world.travel(ALICE, SHAFT)

        [acted] = [event for event in world.events() if isinstance(event, PersonActedEvent)]
        assert (acted.at_spot, acted.actor_as) == (LANDING.spot_id, PersonBody(ALICE))

    def test_travel_from_inside_section_leaves_the_section(self) -> None:
        """区画の中から移動を始めると、区画を出て移動中になる。"""
        world = WorldForActions()
        world.enter_cage(ALICE)
        world.pass_ticks(1)

        world.travel(ALICE, SHAFT)

        assert world.read().facts().whereabouts().is_in_section(PersonBody(ALICE), CAGE) is False


class TestStartTravelRefused:
    """StartTravel が、道を塞ぐ通る条件や、道が無いことを理由に断ることを保証する。"""

    def test_passage_condition_blocking_the_only_route_refuses_with_its_failure_text(self) -> None:
        """唯一の道の通路の通る条件が偽なら、その条件の failure_text を持つ PreconditionRefusal で断られ、その場に残る。"""
        world = WorldForActions()

        reply = world.travel(ALICE, GALLERY)

        assert isinstance(reply, ActionRefused)
        assert isinstance(reply.refusal.reason, PreconditionRefusal)
        assert reply.refusal.text == TextAboutPeople(TextWithUnassignedPeople(GATE_CLOSED_TEXT), {})
        assert world.read().facts().whereabouts().location_of(PersonBody(ALICE)) == AtSpot(
            spot=LANDING.spot_id, section=OpenArea()
        )

    def test_refusal_by_passage_condition_commits_only_the_failed_attempt(self) -> None:
        """通る条件で断られた移動からは ActionAttemptFailedEvent だけが 1 つのまとまりで確定する。"""
        world = WorldForActions()

        world.travel(ALICE, GALLERY)

        assert [[type(event) for event in batch] for batch in world.received.batches] == [[ActionAttemptFailedEvent]]

    def test_failed_attempt_event_holds_the_spot_where_actor_stayed(self) -> None:
        """断られた移動の ActionAttemptFailedEvent は、行う人のいた場所を at_spot に持つ。"""
        world = WorldForActions()

        world.travel(ALICE, GALLERY)

        [failed] = [event for event in world.events() if isinstance(event, ActionAttemptFailedEvent)]
        assert (failed.at_spot, failed.actor_as) == (LANDING.spot_id, PersonBody(ALICE))

    def test_travel_to_where_actor_is_refuses_with_no_route(self) -> None:
        """今いる場所を目的地にすると、NO_ROUTE の RefusalCode で断られる。"""
        world = WorldForActions()

        reply = world.travel(ALICE, LANDING)

        assert isinstance(reply, ActionRefused)
        assert reply.refusal.reason == WorldStateRefusal(RefusalCode(NoRouteToDestinationException.error_code))


class TestWhileOnTheWay:
    """移動の途中の人が、居場所に問われて行っている最中として扱われ、戻されるとすぐにそうでなくなることを保証する。"""

    def test_other_actions_are_refused_as_busy_while_on_the_way(self) -> None:
        """梯子を降りている途中の人が区画に入ろうとすると、行っている最中 (BUSY) の断りで断られる。"""
        world = WorldForActions()
        world.travel(ALICE, SHAFT)

        reply = world.enter_cage(ALICE)

        assert isinstance(reply, ActionRefused)
        assert isinstance(reply.refusal.reason, Busy)

    def test_busy_refusal_on_the_way_carries_the_travel_text(self) -> None:
        """梯子を降りている途中の人の BUSY の断りは、いましていることとして、行き先と出発した場所の名前を入れた移動の文を持つ。"""
        world = WorldForActions()
        world.travel(ALICE, SHAFT)

        reply = world.enter_cage(ALICE)

        assert isinstance(reply, ActionRefused)
        assert reply.refusal.reason == Busy(
            TextAboutPeople(TextWithUnassignedPeople("travelしている shaft landing"), {})
        )

    def test_person_turned_back_by_a_closed_passage_can_act_right_away(self) -> None:
        """梯子が無くなって出発した場所へ戻された人は、本来の到着より前でも、区画に入れる。"""
        world = WorldForActions()
        world.travel(ALICE, SHAFT)
        world.scope.run(lambda session: session.aggregates().passages().remove(LADDER))
        assert isinstance(
            AcceptWorldTimePassage(world.scope, world.design)(AcceptWorldTimePassageCommand()), WorldTimePassed
        )

        assert isinstance(world.enter_cage(ALICE), ActionDone)

    def test_what_the_traveller_is_doing_is_the_travel_text_with_where_from_and_where_to(self) -> None:
        """梯子を降りている途中の人の身体の「していること」は、移動のしていることの文に出発した場所 landing と行き先 shaft を入れたものになる。"""
        world = WorldForActions()
        world.travel(ALICE, SHAFT)

        facts = world.read().facts()
        doing = Oneself.of(ALICE, facts, world.design.action_texts).doing

        assert isinstance(doing, DoingNow)
        assert doing.text.template == "travelしている shaft landing"
        assert doing.until is None

    def test_person_turned_back_by_a_closed_passage_is_doing_nothing(self) -> None:
        """梯子が無くなって戻された人の身体には、していることが無い。"""
        world = WorldForActions()
        world.travel(ALICE, SHAFT)
        world.scope.run(lambda session: session.aggregates().passages().remove(LADDER))
        assert isinstance(
            AcceptWorldTimePassage(world.scope, world.design)(AcceptWorldTimePassageCommand()), WorldTimePassed
        )

        assert Oneself.of(ALICE, world.read().facts(), world.design.action_texts).doing == NotDoingAnything()
