from __future__ import annotations

import pytest

from ai_rpg_world.eventing import DomainEvent, EventHandler
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.exception.game_world_exception import CountBelowZeroException
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.exception.world_progress_exception import WorldAlreadyEndedException
from ai_rpg_world.game_world.domain.objects_and_items import Item, ItemInstanceId, ItemLeftWorldEvent
from ai_rpg_world.game_world.domain.person import Died, PersonDiedEvent, PersonOutcomes, WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody, Route, Whereabouts
from ai_rpg_world.game_world.domain.world_progress import WorldEndedEvent, WorldEnding, WorldStage
from ai_rpg_world.game_world.domain.world_records import WorldFlagRaisedEvent, WorldFlags
from tests.game_world.application.changes_recorded import ChangesRecorded
from tests.game_world.application.world_for_handler_tests import WORLD as HANDLER_WORLD
from tests.game_world.application.world_for_handler_tests import WiredWorld, falls_and_dies, healthy
from tests.game_world.application.world_for_handler_tests import rules as handler_world_rules
from tests.game_world.application.world_for_scope_tests import (
    BELL,
    DOOR,
    GATE,
    ROPE,
    WORLD,
    BatchesReceived,
    OnFlagRaised,
    end_world,
    raise_flag,
    raised,
    store_holding,
)
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import character, compose_world, nouns, passage, spot, world_stage


def _raise_bell_then_end_world(session: WorldSession) -> None:
    raise_flag(BELL)(session)
    end_world(session)


class TestCommandScopeRefusal:
    """CommandScope.run の中で集約が断ったとき、範囲を巻き戻して例外を呼び出し元に返すことを保証する。"""

    def test_refusal_in_scope_leaves_no_change_reaches_caller_and_delivers_nothing(self) -> None:
        """終わった世界で旗を立ててから世界を終わらせようとすると WorldAlreadyEndedException が呼び出し元に届き、旗は立っておらず、受け口にもハンドラにも何も配られない。"""
        store = store_holding(WorldFlags.start(WORLD), WorldEnding(WORLD, True))
        distributor = CommittedEventsDistributor()
        scope = CommandScope(store, distributor)
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)
        handler = OnFlagRaised(scope, BELL, raise_flag(DOOR))
        distributor.register_handler(WorldFlagRaisedEvent, handler)

        with pytest.raises(WorldAlreadyEndedException):
            scope.run(_raise_bell_then_end_world)

        assert raised(store, BELL) is False
        assert receiver.batches == []
        assert handler.handled == 0

    def test_domain_exception_without_world_refusal_mark_rolls_back_and_reaches_caller(self) -> None:
        """世界の断りの印の無いドメイン例外 (CountBelowZeroException) も、範囲を巻き戻して呼び出し元に届く。"""
        store = store_holding(WorldFlags.start(WORLD))
        scope = CommandScope(store, CommittedEventsDistributor())

        def raise_bell_then_break(session: WorldSession) -> None:
            raise_flag(BELL)(session)
            raise CountBelowZeroException("a bug in counting")

        with pytest.raises(CountBelowZeroException):
            scope.run(raise_bell_then_break)

        assert raised(store, BELL) is False

    def test_non_domain_exception_rolls_back_and_reaches_caller(self) -> None:
        """ドメイン例外でない例外は、範囲を巻き戻して呼び出し元に届く。"""
        store = store_holding(WorldFlags.start(WORLD))
        scope = CommandScope(store, CommittedEventsDistributor())

        def raise_bell_then_fail(session: WorldSession) -> None:
            raise_flag(BELL)(session)
            raise RuntimeError("bug")

        with pytest.raises(RuntimeError):
            scope.run(raise_bell_then_fail)

        assert raised(store, BELL) is False


class TestCommandScopeCommit:
    """CommandScope.run が確定した範囲のイベントを 1 つのまとまりで配ることを保証する。"""

    def test_committed_scope_events_reach_receiver_as_one_batch_in_order(self) -> None:
        """旗を立ててから世界を終わらせて確定すると、受け口には 2 つのイベントが起きた順に 1 つのまとまりで渡る。"""
        store = store_holding(WorldFlags.start(WORLD), WorldEnding.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        CommandScope(store, distributor).run(_raise_bell_then_end_world)

        assert [[type(event) for event in batch] for batch in receiver.batches] == [
            [WorldFlagRaisedEvent, WorldEndedEvent]
        ]

    def test_item_taken_out_of_world_in_scope_puts_its_event_in_the_batch(self) -> None:
        """範囲の中で品物を世界から出すと、その品物の ItemLeftWorldEvent が確定したまとまりに入る。"""
        rope = ItemInstanceId("rope_1")
        store = store_holding(Item.come_into_world(rope, ROPE, WorldTick(0)))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        CommandScope(store, distributor).run(lambda session: session.aggregates().take_item_out_of_world(rope))

        assert [[type(event) for event in batch] for batch in receiver.batches] == [[ItemLeftWorldEvent]]
        left = receiver.batches[0][0]
        assert isinstance(left, ItemLeftWorldEvent) and left.item == rope

    def test_scope_without_events_hands_nothing_to_receiver(self) -> None:
        """イベントの出ない範囲を確定しても、受け口には何も渡らない。"""
        store = store_holding(WorldFlags.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        CommandScope(store, distributor).run(lambda session: session.facts().flags().is_raised(BELL))

        assert receiver.batches == []

    def test_run_returns_what_the_work_returns_and_keeps_its_change(self) -> None:
        """run は渡した処理の戻り値を返し、処理の変更は確定して次の範囲で読める。"""
        store = store_holding(WorldFlags.start(WORLD))

        def raise_bell_and_answer(session: WorldSession) -> str:
            raise_flag(BELL)(session)
            return "rang"

        answer = CommandScope(store, CommittedEventsDistributor()).run(raise_bell_and_answer)

        assert answer == "rang"
        assert raised(store, BELL) is True


class TestCommandScopeInParts:
    """CommandScope.run が、確定の中で区切った部分ごとにイベントを配ることを保証する (#2346)。"""

    def test_events_before_and_after_the_end_of_a_part_reach_receiver_as_two_batches(self) -> None:
        """旗を立てて部分を区切ってから世界を終わらせると、受け口には旗のまとまりと終わりのまとまりが、この順に別々に渡る。"""
        store = store_holding(WorldFlags.start(WORLD), WorldEnding.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        def raise_bell_end_part_then_end_world(session: WorldSession) -> None:
            raise_flag(BELL)(session)
            session.end_part()
            end_world(session)

        CommandScope(store, distributor).run(raise_bell_end_part_then_end_world)

        assert [[type(event) for event in batch] for batch in receiver.batches] == [
            [WorldFlagRaisedEvent],
            [WorldEndedEvent],
        ]

    def test_end_of_a_part_inside_a_refused_attempt_does_not_split_later_events(self) -> None:
        """鐘の旗のあと、断られた試みの中で扉の旗を立てて部分を区切っても、試みと一緒に区切りも消え、そのあとの門の旗と世界の終わりは鐘と同じ 1 つのまとまりで渡る。"""
        store = store_holding(WorldFlags.start(WORLD), WorldEnding.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        def refused_attempt(session: WorldSession) -> None:
            raise_flag(DOOR)(session)
            session.end_part()
            raise WorldAlreadyEndedException("refused for the test")

        def work(session: WorldSession) -> None:
            raise_flag(BELL)(session)
            session.attempt_apart(lambda: refused_attempt(session))
            raise_flag(GATE)(session)
            end_world(session)

        CommandScope(store, distributor).run(work)

        assert [[type(event) for event in batch] for batch in receiver.batches] == [
            [WorldFlagRaisedEvent, WorldFlagRaisedEvent, WorldEndedEvent]
        ]

    @pytest.mark.parametrize(
        ("ends_part_before_attempt", "expected_batches"),
        [
            pytest.param(False, [[WorldFlagRaisedEvent, WorldEndedEvent]], id="no-earlier-boundary"),
            pytest.param(True, [[WorldFlagRaisedEvent], [WorldEndedEvent]], id="earlier-boundary-at-same-position"),
        ],
    )
    def test_empty_end_of_a_part_is_discarded_when_attempt_is_refused(
        self, ends_part_before_attempt: bool, expected_batches: list[list[type[DomainEvent]]]
    ) -> None:
        """出来事を足さずに区切った試みを断ったら、その区切りだけが消え、同じ位置に先に置いた区切りは残る。"""
        store = store_holding(WorldFlags.start(WORLD), WorldEnding.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)

        def refused_attempt(session: WorldSession) -> None:
            session.end_part()
            raise WorldAlreadyEndedException("refused for the test")

        def work(session: WorldSession) -> None:
            raise_flag(BELL)(session)
            if ends_part_before_attempt:
                session.end_part()
            session.attempt_apart(lambda: refused_attempt(session))
            end_world(session)

        CommandScope(store, distributor).run(work)

        assert [[type(event) for event in batch] for batch in receiver.batches] == expected_batches


class TestChangesCommittedWithTheWorld:
    """CommandScope.run が、世界と一緒に確定する変更を、世界の確定に合わせて書き・配り・捨てることを保証する (#2346)。"""

    def test_changes_are_written_before_the_commit_and_handed_off_after_the_world_events(self) -> None:
        """旗を立てる範囲を確定すると、変更は書かれてから配られ、配られるときには世界のイベントがもう受け口に渡っている。"""
        store = store_holding(WorldFlags.start(WORLD))
        distributor = CommittedEventsDistributor()
        receiver = BatchesReceived()
        distributor.register_receiver(receiver)
        changes = ChangesRecorded(seen_at_hand_off=lambda: len(receiver.batches))

        CommandScope(store, distributor).run(raise_flag(BELL), with_changes=changes)

        assert changes.calls == ["write", "hand_off"]
        assert changes.seen_at_hand_off == 1

    def test_changes_are_discarded_and_not_written_when_the_world_refuses(self) -> None:
        """終わった世界を終わらせようとして断られると、変更は書かれずに捨てられ、配られない。"""
        store = store_holding(WorldEnding(WORLD, True))
        changes = ChangesRecorded()

        with pytest.raises(WorldAlreadyEndedException):
            CommandScope(store, CommittedEventsDistributor()).run(end_world, with_changes=changes)

        assert changes.calls == ["discard"]

    def test_failure_while_writing_the_changes_rolls_back_the_world(self) -> None:
        """変更を書くところで例外が出ると、範囲の中で立てた旗も残らず、変更は捨てられ、例外が呼び出し元に届く。"""
        store = store_holding(WorldFlags.start(WORLD))

        def fail() -> None:
            raise RuntimeError("the play state could not be written")

        changes = ChangesRecorded(on_write=fail)

        with pytest.raises(RuntimeError):
            CommandScope(store, CommittedEventsDistributor()).run(raise_flag(BELL), with_changes=changes)

        assert raised(store, BELL) is False
        assert changes.calls == ["write", "discard"]


_NATSU = PersonId("natsu")


def _world_of_natsu() -> WiredWorld:
    design = compose_world(
        nouns(spots=[spot("cave")], characters=[character("natsu", "cave")]),
        world_rules=handler_world_rules(departed_persons_act=False),
    )
    return WiredWorld(
        design,
        PersonOutcomes.start(HANDLER_WORLD, (_NATSU,)),
        Whereabouts.start(HANDLER_WORLD),
        healthy(_NATSU),
    )


def _natsu_dies_with_outcome(session: WorldSession) -> None:
    falls_and_dies(_NATSU)(session)
    session.aggregates().outcomes().decide(_NATSU, Died(), WorldTick(0))


class _OnPersonDied(EventHandler[PersonDiedEvent]):
    def __init__(self) -> None:
        self.handled = 0

    def handle(self, event: PersonDiedEvent) -> None:
        self.handled += 1


class TestCommandScopeRequiresConsistentWorld:
    """CommandScope.run が、確定しようとする世界の辻褄が合わないとき、確定せずに巻き戻して止めることを保証する。"""

    def test_inconsistent_world_is_rolled_back_before_commit_and_delivers_nothing(self) -> None:
        """ナツが死んで結末を決めないまま確定しようとすると、WorldInconsistentException が呼び出し元に届き、範囲は巻き戻ってナツは生きたままで、受け口にもハンドラにも何も配られない。"""
        world = _world_of_natsu()
        receiver = BatchesReceived()
        world.distributor.register_receiver(receiver)
        handler = _OnPersonDied()
        world.distributor.register_handler(PersonDiedEvent, handler)

        with pytest.raises(WorldInconsistentException, match="natsu is dead but has no outcome"):
            world.scope.run(falls_and_dies(_NATSU))

        assert world.read(lambda session: session.facts().vitals(_NATSU).is_dead()) is False
        assert receiver.batches == []
        assert handler.handled == 0

    def test_consistent_commit_reaches_receivers_and_handlers(self) -> None:
        """ナツが死んだ同じ確定で結末も決めれば、死は確定し、受け口に 1 つの束が届き、死んだことのハンドラが 1 回動く。"""
        world = _world_of_natsu()
        receiver = BatchesReceived()
        world.distributor.register_receiver(receiver)
        handler = _OnPersonDied()
        world.distributor.register_handler(PersonDiedEvent, handler)

        world.scope.run(_natsu_dies_with_outcome)

        assert world.read(lambda session: session.facts().vitals(_NATSU).is_dead()) is True
        assert len(receiver.batches) == 1
        assert handler.handled == 1

    def test_stage_entered_without_its_effects_is_rolled_back_before_commit(self) -> None:
        """夜明けに入って効果を当てないまま確定しようとすると、WorldInconsistentException が呼び出し元に届き、範囲は巻き戻って夜のままで、受け口には何も配られない (#2534)。"""
        night, dawn = world_stage("night"), world_stage("dawn")
        design = compose_world(nouns(world_stages=[night, dawn]), initial_stage=night)
        world = WiredWorld(design, WorldStage.from_initial_stage(HANDLER_WORLD, night, WorldTick(0)))
        receiver = BatchesReceived()
        world.distributor.register_receiver(receiver)

        with pytest.raises(WorldInconsistentException, match="world stage dawn is entered but"):
            world.scope.run(lambda session: session.aggregates().world_stage().enter(dawn, WorldTick(0)))

        assert world.read(lambda session: session.aggregates().world_stage().current().value) == "night"
        assert receiver.batches == []

    def test_fallen_person_still_travelling_is_rolled_back_before_commit(self) -> None:
        """3 tick の道を歩いているナツを、移動を止めずに倒れさせて確定しようとすると、WorldInconsistentException で止まり、範囲は巻き戻ってナツは立ったまま歩いている (#2687)。"""
        cave, road = spot("cave"), passage("road", ("cave", "pass"), travel_ticks=3)
        design = compose_world(
            nouns(spots=[cave, spot("pass")], characters=[character("natsu", "cave")], passages=[road]),
            world_rules=handler_world_rules(departed_persons_act=False),
        )
        whereabouts = Whereabouts.start(HANDLER_WORLD)
        whereabouts.place(PersonBody(_NATSU), cave)
        whereabouts.start_travel(PersonBody(_NATSU), Route(cave.spot_id, (road,)))
        world = WiredWorld(design, PersonOutcomes.start(HANDLER_WORLD, (_NATSU,)), healthy(_NATSU), whereabouts)

        with pytest.raises(WorldInconsistentException, match="natsu has fallen but is still travelling"):
            world.scope.run(
                lambda session: (
                    session.aggregates()
                    .vitals(_NATSU)
                    .take_damage(Damage(100), WorldTick(0), WorldHappening(), happened=UNWATCHED)
                )
            )

        assert world.scope.read(lambda facts: facts.vitals(_NATSU).can_act()) is True


class TestCommandScopeRead:
    """CommandScope.read が、確定も辻褄の確かめもせずに読んだ値を返し、何も配らないことを保証する。"""

    def test_inconsistent_world_can_be_read_and_the_next_commit_still_stops(self) -> None:
        """ナツが死んで結末の無い世界を read で読むと、止まらずに死んでいると返る。同じ世界を run で確定しようとすると WorldInconsistentException で止まる。"""
        world = _world_of_natsu()
        session = world.store.session()
        falls_and_dies(_NATSU)(session)
        session.commit()
        receiver = BatchesReceived()
        world.distributor.register_receiver(receiver)

        assert world.scope.read(lambda facts: facts.vitals(_NATSU).is_dead()) is True
        assert receiver.batches == []
        with pytest.raises(WorldInconsistentException, match="natsu is dead but has no outcome"):
            world.scope.run(lambda session: None)
