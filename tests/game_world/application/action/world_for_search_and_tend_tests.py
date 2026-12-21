from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.action.action_reply import ActionReply
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.search_spot import SearchSpot, SearchSpotCommand
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.action.tend_fallen_person import (
    TendFallenPerson,
    TendFallenPersonCommand,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.built_in_attempts import SpotSearchAttempt, TendAttempt, TravelAttempt
from ai_rpg_world.game_world.domain.condition.chance_condition import ChanceCondition
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.person_conditions import SearchCountAtLeastCondition
from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.condition.subject import Actor
from ai_rpg_world.game_world.domain.declaration.object_and_item import ItemSpecDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.discoverable_declaration import (
    DiscoverableDeclaration,
    Finding,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.item_effects import GiveItemEffect, TakeItemEffect
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.rules.tend_rule import NoTending, TendRule
from ai_rpg_world.game_world.domain.value_object import Count, Damage, PersonId, Probability, Rate, SpotId, WorldId
from ai_rpg_world.game_world.domain.value_object.discoverable_id import DiscoverableId
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_design_for_tests import (
    built_in_action_perceptions,
    character,
    compose_world,
    item_spec,
    nouns,
    passage,
    spot,
)
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

WORLD = WorldId("search_and_tend_world")
ALICE = PersonId("alice")
BOB = PersonId("bob")
CAVE = SpotId("cave")
KEY = item_spec("key")
PEBBLE = item_spec("pebble")
OLD_KEY = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("old_key"),
    spot_id=CAVE,
    found_text=TextWithUnassignedPeople("岩の隙間に古い鍵があった。"),
    condition=SearchCountAtLeastCondition(Actor(), Count(2), NoText()),
    when_found=GiveItemEffect(Actor(), KEY, Count(1)),
    finding=Finding.ONCE_IN_WORLD,
)
SHINY_PEBBLE = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("shiny_pebble"),
    spot_id=CAVE,
    found_text=TextWithUnassignedPeople("光る小石を拾った。"),
    condition=AlwaysHolds(),
    when_found=GiveItemEffect(Actor(), PEBBLE, Count(1)),
    finding=Finding.ONCE_PER_PERSON,
)

SHORE = SpotId("shore")
SUNKEN_KEYHOLE = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("sunken_keyhole"),
    spot_id=SHORE,
    found_text=TextWithUnassignedPeople("砂に埋もれた鍵穴に鍵を差した。"),
    condition=AlwaysHolds(),
    when_found=TakeItemEffect(Actor(), KEY, Count(1)),
    finding=Finding.ONCE_IN_WORLD,
)
CAROL = PersonId("carol")

GROVE = SpotId("grove")
ACORN = item_spec("acorn")
LUCKY_ACORN = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("lucky_acorn"),
    spot_id=GROVE,
    found_text=TextWithUnassignedPeople("落ち葉の下にどんぐりがあった。"),
    condition=ChanceCondition(Probability(0.5), NoText()),
    when_found=GiveItemEffect(Actor(), ACORN, Count(1)),
    finding=Finding.ONCE_PER_PERSON,
)
DAVE = PersonId("dave")

HUT = SpotId("hut")
NOTE = item_spec("note")
TORN_NOTE = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("torn_note"),
    spot_id=HUT,
    found_text=TextWithUnassignedPeople("{actor}は床板の隙間に破れたメモを見つけた。"),
    condition=AlwaysHolds(),
    when_found=GiveItemEffect(Actor(), NOTE, Count(1)),
    finding=Finding.ONCE_PER_PERSON,
)
RUSTY_COIN = DiscoverableDeclaration(
    discoverable_id=DiscoverableId("rusty_coin"),
    spot_id=HUT,
    found_text=TextWithUnassignedPeople("錆びた硬貨も転がっていた。"),
    condition=AlwaysHolds(),
    when_found=GiveItemEffect(Actor(), PEBBLE, Count(1)),
    finding=Finding.ONCE_PER_PERSON,
)
ERIN = PersonId("erin")


class WorldForSearchAndTend:
    def __init__(
        self,
        *,
        tending: TendRule | NoTending = TendRule(revive_hp_rate=Rate(0.5)),
        random: RandomSource | None = None,
        more_in_cave: tuple[DiscoverableDeclaration, ...] = (),
    ) -> None:
        self.design = _design(tending, more_in_cave)
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=WORLD,
            scenario="search_and_tend_world",
            scenario_hash="search_and_tend_world",
            design=self.design,
            random=random if random is not None else SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=WORLD, design=self.design))
        distributor = CommittedEventsDistributor()
        self.events_received: list[DomainEvent] = []
        distributor.register_receiver(self)
        self.scope = CommandScope(self.store, distributor)
        self.carry_out = CarryOutAction(self.scope, self.design)

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.events_received.extend(events)

    def search(self, actor: PersonId) -> ActionReply:
        return SearchSpot(self.carry_out, self.design)(SearchSpotCommand(SpotSearchAttempt(actor)))

    def travel_to_shore(self, actor: PersonId) -> ActionReply:
        shore = self.design.nouns.spot_of(SHORE)
        return StartTravel(self.carry_out, self.design)(StartTravelCommand(TravelAttempt(actor, shore)))

    def tend(self, actor: PersonId, target: PersonId) -> ActionReply:
        return TendFallenPerson(self.carry_out)(TendFallenPersonCommand(TendAttempt(actor, target)))

    def knock_down(self, person: PersonId) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(1000), session.facts().now(), WorldHappening(), happened=UNWATCHED)
            )
        )

    def pass_ticks(self, count: int) -> None:
        for _ in range(count):
            self.scope.run(lambda session: session.clock().advance(self.design.day_night))

    def count_of(self, person: PersonId, spec: ItemSpecDeclaration) -> Count:
        session = self.store.session()
        count = session.facts().inventory(person).count_of(spec.item_spec_id)
        session.roll_back()
        return count

    def read(self) -> WorldSession:
        return self.store.session()


def _design(tending: TendRule | NoTending, more_in_cave: tuple[DiscoverableDeclaration, ...]) -> WorldDesign:
    return compose_world(
        nouns(
            spots=[spot("cave"), spot("shore"), spot("grove"), spot("hut")],
            passages=[
                passage("tunnel", ("cave", "shore")),
                passage("trail", ("shore", "grove")),
                passage("path", ("grove", "hut")),
            ],
            item_specs=[KEY, PEBBLE, ACORN, NOTE],
            characters=[
                character("alice", "cave"),
                character("bob", "cave"),
                character("carol", "shore"),
                character("dave", "grove"),
                character("erin", "hut"),
            ],
        ),
        discoverables=[OLD_KEY, SHINY_PEBBLE, SUNKEN_KEYHOLE, LUCKY_ACORN, TORN_NOTE, RUSTY_COIN, *more_in_cave],
        world_rules=replace(world_rules_for_tests(), tend=tending),
        built_in_action_perceptions_=built_in_action_perceptions(),
    )
