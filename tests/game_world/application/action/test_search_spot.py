from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused, ActionReply
from ai_rpg_world.game_world.application.stimulus_translator import StimulusTranslator
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import NothingNoticed
from ai_rpg_world.game_world.domain.action.action_refusal import WorldStateRefusal
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.subject import Actor
from ai_rpg_world.game_world.domain.effect.body_effects import DamageEffect, HealEffect
from ai_rpg_world.game_world.domain.exception.objects_and_items_exception import NotEnoughItemsOfSpecException
from ai_rpg_world.game_world.domain.exception.whereabouts_exception import OccupantNotAtRouteStartException
from ai_rpg_world.game_world.domain.objects_and_items.spot_search_progress import (
    DiscoverableFoundEvent,
    SpotSearchedEvent,
    SpotSearchFoundNothingEvent,
)
from ai_rpg_world.game_world.domain.value_object import Count, Damage, HealAmount
from ai_rpg_world.game_world.domain.value_object.discoverable_id import DiscoverableId
from tests.game_world.application.action.world_for_search_and_tend_tests import (
    ACORN,
    ALICE,
    BOB,
    CAROL,
    CAVE,
    DAVE,
    ERIN,
    KEY,
    PEBBLE,
    SHINY_PEBBLE,
    SHORE,
    WorldForSearchAndTend,
)


class _ScriptedRandom:
    def __init__(self, *fractions: float) -> None:
        self._fractions = list(fractions)
        self.drawn = 0

    def next_fraction(self) -> float:
        self.drawn += 1
        return self._fractions.pop(0)


def _noticed(reply: ActionReply) -> str | NothingNoticed:
    assert isinstance(reply, ActionDone)
    noticed = reply.outcome.noticed
    return noticed if isinstance(noticed, NothingNoticed) else noticed.template.template


def _found_nothing(world: WorldForSearchAndTend) -> list[tuple[object, object]]:
    return [
        (event.spot_id, event.searcher)
        for event in world.events_received
        if isinstance(event, SpotSearchFoundNothingEvent)
    ]


def _found(world: WorldForSearchAndTend) -> list[tuple[DiscoverableId, object]]:
    return [
        (event.discoverable_id, event.finder)
        for event in world.events_received
        if isinstance(event, DiscoverableFoundEvent)
    ]


class TestSearchSpot:
    """SearchSpot が、調べた回数を数え、条件を満たした見つかる物を見つけさせ、その効果を起こすことを保証する。"""

    def test_search_adds_to_search_count_at_actors_spot(self) -> None:
        """洞窟で調べると ActionDone が返り、alice の洞窟での調べた回数が 1 になり、SpotSearchedEvent が配られる。"""
        world = WorldForSearchAndTend()

        reply = world.search(ALICE)

        assert isinstance(reply, ActionDone)
        session = world.read()
        assert session.facts().search_progress(CAVE).search_count(ALICE) == Count(1)
        session.roll_back()
        assert any(isinstance(event, SpotSearchedEvent) for event in world.events_received)

    def test_discoverable_is_found_once_its_condition_holds(self) -> None:
        """「2 回調べたら」が条件の古い鍵は、1 回目では見つからず、2 回目で見つかって鍵が 1 つ荷に入る。"""
        world = WorldForSearchAndTend()

        world.search(ALICE)
        assert world.count_of(ALICE, KEY) == Count(0)
        world.pass_ticks(1)
        world.search(ALICE)

        assert world.count_of(ALICE, KEY) == Count(1)
        assert (DiscoverableId("old_key"), ALICE) in _found(world)

    def test_once_in_world_discoverable_is_not_found_again_by_anyone(self) -> None:
        """alice が見つけた古い鍵 (世界に 1 回) は、alice が調べ直しても bob が 2 回調べても見つからず、鍵は増えない。"""
        world = WorldForSearchAndTend()
        world.search(ALICE)
        world.pass_ticks(1)
        world.search(ALICE)

        world.pass_ticks(1)
        world.search(ALICE)
        world.search(BOB)
        world.pass_ticks(1)
        world.search(BOB)

        assert world.count_of(ALICE, KEY) == Count(1)
        assert world.count_of(BOB, KEY) == Count(0)
        assert [found for found in _found(world) if found[0] == DiscoverableId("old_key")] == [
            (DiscoverableId("old_key"), ALICE)
        ]

    def test_once_per_person_discoverable_is_found_once_by_each_person(self) -> None:
        """光る小石 (1 人に 1 回) は、alice と bob がそれぞれ 1 回ずつ見つけ、alice が調べ直しても 2 つ目は見つからない。"""
        world = WorldForSearchAndTend()

        world.search(ALICE)
        world.search(BOB)
        world.pass_ticks(1)
        world.search(ALICE)

        assert world.count_of(ALICE, PEBBLE) == Count(1)
        assert world.count_of(BOB, PEBBLE) == Count(1)

    def test_refused_when_found_effect_rolls_back_the_search(self) -> None:
        """見つけたときに鍵を取る効果が、鍵を持たない carol で断られると、浜で調べた回数は 0 のままで、見つけた記録も残らない。"""
        world = WorldForSearchAndTend()

        reply = world.search(CAROL)

        assert isinstance(reply, ActionRefused)
        assert reply.refusal.reason == WorldStateRefusal(RefusalCode(NotEnoughItemsOfSpecException.error_code))
        session = world.read()
        assert session.facts().search_progress(SHORE).search_count(CAROL) == Count(0)
        session.roll_back()
        assert _found(world) == []

    def test_healing_from_a_find_after_falling_from_another_find_is_skipped(self) -> None:
        """1 回の探索で、罠に掛かって倒れ、続けて薬の壺 (回復) も見つけると、回復は飛ばされ、探索は断られず、罠も壺も見つけたことになり、Alice は倒れている (#2604)。"""
        trap = replace(
            SHINY_PEBBLE, discoverable_id=DiscoverableId("trap"), when_found=DamageEffect(Actor(), Damage(1000))
        )
        balm = replace(
            SHINY_PEBBLE, discoverable_id=DiscoverableId("balm"), when_found=HealEffect(Actor(), HealAmount(5))
        )
        world = WorldForSearchAndTend(more_in_cave=(trap, balm))

        reply = world.search(ALICE)

        assert isinstance(reply, ActionDone)
        assert {found for found, _ in _found(world)} >= {DiscoverableId("trap"), DiscoverableId("balm")}
        assert world.read().aggregates().vitals(ALICE).can_act() is False

    def test_person_on_the_way_is_refused_and_search_is_not_counted(self) -> None:
        """浜へ向かう道の途中にいる alice が調べると、行っている最中 (BUSY) の断りで断られ、洞窟で調べた回数は増えない。"""
        world = WorldForSearchAndTend()
        world.travel_to_shore(ALICE)
        world.pass_ticks(1)

        reply = world.search(ALICE)

        assert isinstance(reply, ActionRefused)
        assert isinstance(reply.refusal.reason, Busy)
        session = world.read()
        assert session.facts().search_progress(CAVE).search_count(ALICE) == Count(0)
        session.roll_back()


class TestSearchTellsTheSearcher:
    """SearchSpot が、効果の前に一度だけ決めた「この探索で何が見つかるか」から、探した本人が知ったことを決めることを保証する (#2383)。"""

    def test_search_that_finds_nothing_tells_the_searcher_so(self) -> None:
        """光る小石と古い鍵を見つけ終えた alice が 3 回目に洞窟を調べると、本人が知ったことは「辺りを探したが、何も見つからなかった。」で、SpotSearchFoundNothingEvent が配られる。"""
        world = WorldForSearchAndTend()
        world.search(ALICE)
        world.pass_ticks(1)
        world.search(ALICE)
        world.pass_ticks(1)

        reply = world.search(ALICE)

        assert _noticed(reply) == "辺りを探したが、何も見つからなかった。"
        assert _found_nothing(world) == [(CAVE, ALICE)]

    def test_search_that_finds_something_tells_its_found_text(self) -> None:
        """1 回目に光る小石を見つけた alice の本人が知ったことは、作者の found_text「光る小石を拾った。」で、SpotSearchFoundNothingEvent は出ない (#2387)。"""
        world = WorldForSearchAndTend()

        reply = world.search(ALICE)

        assert _noticed(reply) == "光る小石を拾った。"
        assert _found_nothing(world) == []

    def test_two_found_at_once_are_told_as_one_text_in_declared_order(self) -> None:
        """小屋で破れたメモと錆びた硬貨が同時に見つかると、宣言の順に区切りを入れずにつないだ 1 つの文になり、{actor} は探した erin を指す (#2387)。"""
        world = WorldForSearchAndTend()

        reply = world.search(ERIN)

        assert isinstance(reply, ActionDone)
        noticed = reply.outcome.noticed
        assert not isinstance(noticed, NothingNoticed)
        assert (noticed.template.template, dict(noticed.people)) == (
            "{actor}は床板の隙間に破れたメモを見つけた。錆びた硬貨も転がっていた。",
            {"actor": ERIN},
        )

    def test_found_text_reaches_no_one_else(self) -> None:
        """alice が光る小石を見つけても、その探索で配られたイベントから作る刺激のどれにも「光る小石を拾った。」は無い。found_text は探した本人の結末にだけ入る (#2387)。"""
        world = WorldForSearchAndTend()

        world.search(ALICE)

        session = world.read()
        texts = [
            stimulus.described().text
            for event in world.events_received
            for stimulus in StimulusTranslator().stimuli_of(event, world.design, session.facts())
        ]
        session.roll_back()
        assert texts
        assert not any("光る小石を拾った。" in text for text in texts)

    def test_condition_on_search_count_counts_this_search(self) -> None:
        """「2 回調べたら」の古い鍵は、2 回目の探索で見つかったことになり、その回の本人が知ったことは鍵の found_text になる。"""
        world = WorldForSearchAndTend()
        world.search(ALICE)
        world.pass_ticks(1)

        reply = world.search(ALICE)

        assert _noticed(reply) == "岩の隙間に古い鍵があった。"
        assert world.count_of(ALICE, KEY) == Count(1)
        assert _found_nothing(world) == []

    @pytest.mark.parametrize(
        ("fraction", "acorns", "noticed"),
        [(0.1, Count(1), "落ち葉の下にどんぐりがあった。"), (0.9, Count(0), "辺りを探したが、何も見つからなかった。")],
    )
    def test_chance_is_drawn_once_and_the_effect_follows_it(
        self, fraction: float, acorns: Count, noticed: str | NothingNoticed
    ) -> None:
        """五分五分で見つかるどんぐりを dave が探すと、乱数は 1 回だけ引かれ、当たれば (0.1) どんぐりが荷に入りその found_text を知り、外れれば (0.9) どんぐりは入らず「何も見つからなかった」と知る。"""
        random = _ScriptedRandom(fraction)
        world = WorldForSearchAndTend(random=random)

        reply = world.search(DAVE)

        assert random.drawn == 1
        assert world.count_of(DAVE, ACORN) == acorns
        assert _noticed(reply) == noticed
