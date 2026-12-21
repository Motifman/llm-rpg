from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TypeVar

import pytest

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import AgentMove, FrozenJsonObject, JsonValue, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused, ActionReply
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.cast_ballot import CastBallot, CastBallotCommand
from ai_rpg_world.game_world.application.action.drop_item import DropItem, DropItemCommand
from ai_rpg_world.game_world.application.action.enter_section import EnterSection, EnterSectionCommand
from ai_rpg_world.game_world.application.action.hand_over_items import HandOverItems, HandOverItemsCommand
from ai_rpg_world.game_world.application.action.hold_item import HoldItem, HoldItemCommand
from ai_rpg_world.game_world.application.action.interact_with_carried_item import (
    InteractWithCarriedItem,
    InteractWithCarriedItemCommand,
)
from ai_rpg_world.game_world.application.action.interact_with_object import (
    InteractWithObject,
    InteractWithObjectCommand,
)
from ai_rpg_world.game_world.application.action.interact_with_person import (
    InteractWithPerson,
    InteractWithPersonCommand,
)
from ai_rpg_world.game_world.application.action.introduce_self import IntroduceSelf, IntroduceSelfCommand
from ai_rpg_world.game_world.application.action.leave_section import LeaveSection, LeaveSectionCommand
from ai_rpg_world.game_world.application.action.pick_up_ground_item import PickUpGroundItem, PickUpGroundItemCommand
from ai_rpg_world.game_world.application.action.put_away_item import PutAwayItem, PutAwayItemCommand
from ai_rpg_world.game_world.application.action.search_spot import SearchSpot, SearchSpotCommand
from ai_rpg_world.game_world.application.action.speak import Speak, SpeakCommand
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.action.tend_fallen_person import TendFallenPerson, TendFallenPersonCommand
from ai_rpg_world.game_world.application.action.use_item import UseItem, UseItemCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_perception_senses import WorldPerceptionSenses
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_arguments import (
    ArgumentsNotChosen,
    ChosenArguments,
    TextArgumentValue,
)
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_refusal import WorldStateRefusal
from ai_rpg_world.game_world.domain.action.argument_declaration import ArgumentDeclaration, ItemArgument, TextArgument
from ai_rpg_world.game_world.domain.action.available_actions import (
    AvailableAction,
    Doable,
    HiddenAction,
    NotNow,
)
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    EnterSectionAttempt,
    GroundItemPickupAttempt,
    GroupDecisionBallotAttempt,
    HoldItemAttempt,
    IntroductionAttempt,
    ItemDropAttempt,
    ItemHandOverAttempt,
    ItemUseAttempt,
    LeaveSectionAttempt,
    ListeningAttempt,
    PutAwayItemAttempt,
    SpeechAttempt,
    SpotSearchAttempt,
    TendAttempt,
    TravelAttempt,
    WaitAttempt,
)
from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
from ai_rpg_world.game_world.domain.action.chosen_action import (
    ChosenActionAttempts,
    ChosenActionReading,
    MisfitChosenAction,
)
from ai_rpg_world.game_world.domain.action.interaction_attempts import (
    CarriedItemInteractionAttempt,
    ObjectInteractionAttempt,
    PersonInteractionAttempt,
    SomeoneInTheDark,
)
from ai_rpg_world.game_world.domain.action.offered_action import (
    BALLOT,
    CONTENT,
    DECISION,
    DESTINATION,
    HOW,
    INTERACTION_TARGET,
    ITEM,
    LISTENER,
    REACH,
    RECIPIENT,
    SECTION_MOVE,
    ActionChoiceKind,
    OfferedAction,
    OfferedFreeText,
    OfferedItemPick,
    OfferedStep,
    OfferedValue,
)
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechContentNotChosen, Whisper
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.condition.argument_condition import ArgumentEqualsCondition
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition, NotCondition
from ai_rpg_world.game_world.domain.condition.flag_conditions import FlagIsRaisedCondition
from ai_rpg_world.game_world.domain.condition.membership_condition import IsMemberCondition
from ai_rpg_world.game_world.domain.condition.subject import Actor, Target
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.character.group_declaration import (
    GroupDeclaration,
    GroupingDeclaration,
    MembershipVisibility,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item import ObjectAppearance
from ai_rpg_world.game_world.domain.declaration.progress import (
    FlagDeclaration,
    GroupDecisionDeclaration,
    OutcomeDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.spot import SpotDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.interaction_declaration import InteractionDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.item_use_declaration import ItemUseDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.noun_interaction_declarations import (
    ItemInteractionDeclaration,
    ObjectInteractionDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.body_effects import DamageEffect
from ai_rpg_world.game_world.domain.effect.flag_effects import RaiseFlagEffect
from ai_rpg_world.game_world.domain.effect.item_effects import Anywhere, ItemByArgument, MoveItemEffect
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.exception.action_exception import (
    ActionNotOfferedException,
    ArgumentsNotChosenException,
    SeveralItemsNotOfferedException,
)
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PersonRef, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person import DeclaredOutcome
from ai_rpg_world.game_world.domain.person.life_state import Dead, WorldHappening
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.rules.tend_rule import NoTending, TendRule
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    FlagId,
    GroupId,
    GroupingId,
    InteractionId,
    OutcomeId,
    PersonId,
    Rate,
    Ticks,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.domain.world_progress import Abstain, VoteFor
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.verb_declarations_for_tests import (
    everyone_votes_on,
    lever_pulled_quietly,
    pull_lever,
    seen_clearly_only,
)
from tests.game_world.support.verb_parts_for_tests import ChangesNothing
from tests.game_world.support.world_design_for_tests import (
    access_to,
    built_in_action_perceptions,
    character,
    compose_world,
    group_decision,
    item_spec,
    nouns,
    obj,
    passage,
    section,
    spot,
)
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_Read = TypeVar("_Read")
_WORLD = WorldId("list_available_actions_world")
_ALICE, _BOB, _CAROL = PersonId("alice"), PersonId("bob"), PersonId("carol")
_NOW = WorldTick(0)
_KEY_FOUND = FlagDeclaration(FlagId("key_found"), initially_raised=False)
_DOOR_OPENED = FlagDeclaration(FlagId("door_opened"), initially_raised=False)
_LAMP_LIT = FlagDeclaration(FlagId("lamp_lit"), initially_raised=False)
_NO_KEY_TEXT = "鍵が無い。"
_LAMP = item_spec("lamp")
_ROCK = item_spec("rock")
_ROPE = item_spec("rope")
_DOOR = replace(obj("door", "mine"), appearance=ObjectAppearance(seen_in_dark=True, hidden_until_revealed=False))
_CART = section("cart", "mine")
_MINE_EXIT = passage("mine_exit", ("mine", "outside"))
_UNLOCK = replace(
    pull_lever(()),
    interaction_id=InteractionId("unlock"),
    display_label=DisplayName("unlock"),
    precondition=FlagIsRaisedCondition(_KEY_FOUND, TextWithUnassignedPeople(_NO_KEY_TEXT)),
    effect=RaiseFlagEffect(_DOOR_OPENED),
)
_KNOCK = replace(pull_lever(()), interaction_id=InteractionId("knock"), display_label=DisplayName("knock"))
_WOLVES = GroupDeclaration(
    group_id=GroupId("wolves"),
    grouping=GroupingDeclaration(grouping_id=GroupingId("side"), visibility=MembershipVisibility.NOBODY, changes=False),
    members_know_each_other=False,
)
_NOT_A_WOLF_TEXT = "仲間ではない。"
_CARVE = replace(
    pull_lever((ArgumentDeclaration(ArgumentName("words"), TextArgument(writes=DisplayName("書く言葉"))),)),
    interaction_id=InteractionId("carve"),
    display_label=DisplayName("carve"),
)
_ALREADY_OPEN_TEXT = "扉はもう開いている。"
_OPEN_WITH_CODE = replace(
    pull_lever((ArgumentDeclaration(ArgumentName("code"), TextArgument(writes=DisplayName("書く言葉"))),)),
    interaction_id=InteractionId("open_with_code"),
    display_label=DisplayName("open_with_code"),
    precondition=AllOfCondition(
        children=(
            NotCondition(FlagIsRaisedCondition(_DOOR_OPENED, NoText()), TextWithUnassignedPeople(_ALREADY_OPEN_TEXT)),
            ArgumentEqualsCondition(ArgumentName("code"), TextArgumentValue("1907"), NoText()),
        ),
        failure_text=TextWithUnassignedPeople("扉はびくともしない。"),
    ),
    effect=RaiseFlagEffect(_DOOR_OPENED),
)
_RUB = replace(
    pull_lever(()),
    interaction_id=InteractionId("rub"),
    display_label=DisplayName("rub"),
    effect=RaiseFlagEffect(_KEY_FOUND),
)
_TAP: InteractionDeclaration = replace(
    pull_lever(()),
    interaction_id=InteractionId("tap"),
    display_label=DisplayName("tap"),
    effect=DamageEffect(Target(), Damage(1)),
    perceived_as=replace(
        lever_pulled_quietly(),
        witness=seen_clearly_only("{actor}が{target}の肩を叩いた。"),
        target=seen_clearly_only("{actor}に肩を叩かれた。"),
    ),
    reaches_unseen=True,
)
_WAVE: InteractionDeclaration = replace(
    _TAP,
    interaction_id=InteractionId("wave"),
    display_label=DisplayName("wave"),
    effect=ChangesNothing(),
    reaches_unseen=False,
)
_HOWL_WITH: InteractionDeclaration = replace(
    _WAVE,
    interaction_id=InteractionId("howl_with"),
    display_label=DisplayName("howl_with"),
    precondition=IsMemberCondition(Target(), _WOLVES, TextWithUnassignedPeople(_NOT_A_WOLF_TEXT)),
)
_GREET_BY_KEY: InteractionDeclaration = replace(
    _TAP,
    interaction_id=InteractionId("greet_by_key"),
    display_label=DisplayName("greet_by_key"),
    precondition=FlagIsRaisedCondition(_KEY_FOUND, TextWithUnassignedPeople(_NO_KEY_TEXT)),
)


def _mine(lighting: Lighting) -> SpotDeclaration:
    mine = spot("mine")
    return replace(mine, atmosphere=replace(mine.atmosphere, lighting=lighting))


_RESCUED = OutcomeDeclaration(
    outcome_id=OutcomeId("rescued"),
    announcement=TextWithUnassignedPeople("{each_person}は外へ出た。"),
)


def _rescue_alice(session: WorldSession) -> None:
    session.aggregates().outcomes().decide(_ALICE, DeclaredOutcome(_RESCUED), WorldTick(0))
    session.aggregates().whereabouts().remove(PersonBody(_ALICE))


class _Mine:
    """坑道に alice・bob・carol がいる。alice はランプを手に持ち、石を荷に入れている。bob は倒れていて、地面にロープがある。扉と、乗り込めるトロッコ、外への通路がある。"""

    def __init__(
        self,
        lighting: Lighting = Lighting.BRIGHT,
        *,
        object_interactions: tuple[InteractionDeclaration, ...] = (_UNLOCK, _KNOCK),
        person_interactions: tuple[InteractionDeclaration, ...] = (_WAVE,),
        tending: TendRule | NoTending = TendRule(revive_hp_rate=Rate(0.5)),
    ) -> None:
        self.design = _design(lighting, object_interactions, person_interactions, tending)
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="list_available_actions_world",
            scenario_hash="list_available_actions_world",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        self.scope = CommandScope(self.store, CommittedEventsDistributor())
        self.carry_out = CarryOutAction(self.scope, self.design)
        self.rope = self.scope.run(_drop_rope_and_fell_bob)

    def lists(self, person: PersonId = _ALICE) -> tuple[AvailableAction, ...]:
        return ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person)).actions

    def tries(self, attempt: ActionAttempt) -> ActionReply:
        design, carry_out = self.design, self.carry_out
        if isinstance(attempt, SpotSearchAttempt):
            return SearchSpot(carry_out, design)(SearchSpotCommand(attempt))
        if isinstance(attempt, IntroductionAttempt):
            return IntroduceSelf(carry_out)(IntroduceSelfCommand(attempt))
        if isinstance(attempt, TravelAttempt):
            return StartTravel(carry_out, design)(StartTravelCommand(attempt))
        if isinstance(attempt, GroundItemPickupAttempt):
            return PickUpGroundItem(carry_out)(PickUpGroundItemCommand(attempt))
        if isinstance(attempt, ItemDropAttempt):
            return DropItem(carry_out)(DropItemCommand(attempt))
        if isinstance(attempt, HoldItemAttempt):
            return HoldItem(carry_out)(HoldItemCommand(attempt))
        if isinstance(attempt, PutAwayItemAttempt):
            return PutAwayItem(carry_out)(PutAwayItemCommand(attempt))
        if isinstance(attempt, ItemUseAttempt):
            return UseItem(carry_out, design)(UseItemCommand(attempt))
        if isinstance(attempt, TendAttempt):
            return TendFallenPerson(carry_out)(TendFallenPersonCommand(attempt))
        if isinstance(attempt, ItemHandOverAttempt):
            return HandOverItems(carry_out)(HandOverItemsCommand(attempt))
        if isinstance(attempt, EnterSectionAttempt):
            return EnterSection(carry_out, design)(EnterSectionCommand(attempt))
        if isinstance(attempt, LeaveSectionAttempt):
            return LeaveSection(carry_out, design)(LeaveSectionCommand(attempt))
        if isinstance(attempt, ObjectInteractionAttempt):
            return InteractWithObject(carry_out, design)(InteractWithObjectCommand(attempt))
        if isinstance(attempt, CarriedItemInteractionAttempt):
            return InteractWithCarriedItem(carry_out, design)(InteractWithCarriedItemCommand(attempt))
        if isinstance(attempt, PersonInteractionAttempt):
            return InteractWithPerson(carry_out, design)(InteractWithPersonCommand(attempt))
        if isinstance(attempt, WaitAttempt):
            return carry_out(attempt, _ChangesNothing())
        raise AssertionError(f"no use case for {attempt}")

    def lamp(self) -> ItemInstanceId:
        return self._read(lambda facts: facts.inventory(_ALICE).held_items()[0])

    def rock(self) -> ItemInstanceId:
        return self._read(lambda facts: facts.inventory(_ALICE).packed_items()[0])

    def enter_cart(self) -> None:
        self.scope.run(
            lambda session: session.aggregates().whereabouts().enter_section(PersonBody(_ALICE), _CART, frozenset())
        )

    def open_door(self) -> None:
        self.scope.run(
            lambda session: session.aggregates().flags().raise_flag(_DOOR_OPENED, ActionAttemptForTests(actor_id=_BOB))
        )

    def offered(
        self, attempt: ActionAttempt, items_seen_on: dict[PersonId, tuple[ItemInstanceId, ...]] | None = None
    ) -> OfferedAction:
        def read(facts: WorldFacts) -> OfferedAction:
            people = WorldPerceptionSenses(facts).view_for(_ALICE)
            return attempt.offered_as(ChoiceWording(_ALICE, self.design, facts, people, items_seen_on or {}))

        return self._read(read)

    def ref_of(self, person: PersonId) -> PersonRef:
        return self._read(lambda facts: WorldPerceptionSenses(facts).view_for(_ALICE).ref_of(person))

    def keep_alice_busy(self) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(_ALICE)
                .start_acting(busy_until(_NOW + Ticks(5), pull_lever(()).exertion), session.facts().rules().fatigue)
            )
        )

    def next_fraction(self) -> float:
        return self._read(lambda facts: facts.random().next_fraction())

    def _read(self, read: Callable[[WorldFacts], _Read]) -> _Read:
        session = self.store.session()
        value = read(session.facts())
        session.roll_back()
        return value


class _ChangesNothing:
    def unmet_precondition(self, attempt: ActionAttempt, facts: WorldFacts) -> None:
        return None

    def change_world(self, attempt: ActionAttempt, facts: WorldFacts, world: WorldAggregates) -> Ticks:
        return Ticks(0)


def _drop_rope_and_fell_bob(session: WorldSession) -> ItemInstanceId:
    world = session.aggregates()
    rope = world.bring_item_into_world(_ROPE, _NOW)
    world.ground_items(_mine(Lighting.BRIGHT).spot_id).place(rope)
    world.vitals(_BOB).take_damage(Damage(999), _NOW, WorldHappening(), happened=UNWATCHED)
    return rope


def _design(
    lighting: Lighting,
    object_interactions: tuple[InteractionDeclaration, ...],
    person_interactions: tuple[InteractionDeclaration, ...],
    tending: TendRule | NoTending,
) -> WorldDesign:
    return compose_world(
        nouns(
            flags=[_KEY_FOUND, _DOOR_OPENED, _LAMP_LIT],
            spots=[_mine(lighting), spot("outside")],
            passages=[_MINE_EXIT],
            objects=[_DOOR],
            item_specs=[_LAMP, _ROCK, _ROPE],
            outcomes=[_RESCUED],
            groupings=[_WOLVES.grouping],
            groups=[_WOLVES],
            sections=[_CART],
            characters=[
                replace(
                    character("alice", "mine"),
                    initial_items=(_LAMP.item_spec_id, _ROCK.item_spec_id),
                    initial_held=(_LAMP.item_spec_id,),
                ),
                replace(character("bob", "mine"), initial_groups=(_WOLVES.group_id,)),
                character("carol", "mine"),
            ],
        ),
        object_interactions=[ObjectInteractionDeclaration(obj=_DOOR, interaction=i) for i in object_interactions],
        item_interactions=[ItemInteractionDeclaration(item_spec=_LAMP, interaction=_RUB)],
        item_uses=[ItemUseDeclaration(item_spec=_LAMP, effect=RaiseFlagEffect(_LAMP_LIT))],
        section_accesses=[access_to(_CART)],
        person_interactions=person_interactions,
        world_rules=replace(world_rules_for_tests(), tend=tending),
        built_in_action_perceptions_=built_in_action_perceptions(),
    )


_UNWORDED = SpeechContentNotChosen()


def _worded(attempts: list[ActionAttempt]) -> list[ActionAttempt]:
    return [
        a
        for a in attempts
        if not isinstance(a, SpeechAttempt)
        and not (isinstance(a, ObjectInteractionAttempt) and isinstance(a.arguments, ArgumentsNotChosen))
    ]


def _doable(actions: tuple[AvailableAction, ...]) -> list[ActionAttempt]:
    return [action.attempt for action in actions if isinstance(action.standing, Doable)]


def _not_now(actions: tuple[AvailableAction, ...]) -> list[ActionAttempt]:
    return [action.attempt for action in actions if isinstance(action.standing, NotNow)]


def _reason_of(actions: tuple[AvailableAction, ...], attempt: ActionAttempt) -> str:
    standing = next(action.standing for action in actions if action.attempt == attempt)
    assert isinstance(standing, NotNow)
    return standing.reason.template.template


class TestListAvailableActions:
    """ListAvailableActions が、場面に見えるものと持ち物を候補にし、試したときと同じ確認でできる・できないに分ける挙動を保証する。"""

    def test_bright_mine_lists_every_candidate_from_surroundings_and_belongings(self) -> None:
        """明るい坑道で alice が一覧を求めると、探す・待つ、ふつうの声で話す・叫ぶ・carol にささやく、外への移動、ロープを拾う、ランプと石を置く、石を持つ、ランプをしまう・使う・磨く、bob の介抱、carol へランプと石を渡す、トロッコに乗る、扉を叩く、bob と carol に手を振る、ができるにこの順で並び、扉を開けるができないに並ぶ。"""
        mine = _Mine()
        lamp, rock = mine.lamp(), mine.rock()
        door, cart = mine.design.nouns.object_of(_DOOR.object_id), mine.design.section_access(_CART.section_id)
        outside = mine.design.nouns.spot_of(spot("outside").spot_id)

        actions = mine.lists()

        assert _doable(actions) == list[ActionAttempt](
            [
                SpotSearchAttempt(_ALICE),
                WaitAttempt(_ALICE, NoReason()),
                SpeechAttempt(_ALICE, OrdinaryVoice(), _UNWORDED),
                SpeechAttempt(_ALICE, Shout(), _UNWORDED),
                SpeechAttempt(_ALICE, Whisper(_CAROL), _UNWORDED),
                SpeechAttempt(_ALICE, OrdinaryVoice(_CAROL), _UNWORDED),
                SpeechAttempt(_ALICE, Shout(_CAROL), _UNWORDED),
                IntroductionAttempt(_ALICE),
                TravelAttempt(_ALICE, outside),
                GroundItemPickupAttempt(_ALICE, mine.rope),
                ItemDropAttempt(_ALICE, lamp),
                ItemDropAttempt(_ALICE, rock),
                HoldItemAttempt(_ALICE, rock),
                PutAwayItemAttempt(_ALICE, lamp),
                ItemUseAttempt(_ALICE, lamp),
                TendAttempt(_ALICE, _BOB),
                ItemHandOverAttempt(_ALICE, _CAROL, (lamp,)),
                ItemHandOverAttempt(_ALICE, _CAROL, (rock,)),
                EnterSectionAttempt(_ALICE, cart),
                ObjectInteractionAttempt(_ALICE, door, _KNOCK, ChosenArguments()),
                CarriedItemInteractionAttempt(_ALICE, lamp, _RUB, ChosenArguments()),
                PersonInteractionAttempt(_ALICE, _CAROL, _WAVE, ChosenArguments()),
                PersonInteractionAttempt(_ALICE, _BOB, _WAVE, ChosenArguments()),
            ]
        )
        assert _not_now(actions) == [ObjectInteractionAttempt(_ALICE, door, _UNLOCK, ChosenArguments())]

    def test_every_doable_action_goes_through_when_tried(self) -> None:
        """明るい坑道でできるに分けた行為のうち、値を選ぶ必要の無いものは、1 つずつ新しい坑道で試すと、どれも断られずに通る。"""
        doable = _worded(_doable(_Mine().lists()))

        replies = [(attempt, _Mine().tries(attempt)) for attempt in doable]

        assert [(attempt, reply) for attempt, reply in replies if not isinstance(reply, ActionDone)] == []
        assert len(replies) == 18

    def test_not_now_action_is_refused_when_tried_with_the_same_text(self) -> None:
        """鍵が無いあいだ、扉を開けるはできないに分かれ、理由は作者の failure_text。試すと同じ文で断られる。"""
        mine = _Mine()
        actions = mine.lists()
        [unlock] = _not_now(actions)

        reply = mine.tries(unlock)

        assert _reason_of(actions, unlock) == _NO_KEY_TEXT
        assert isinstance(reply, ActionRefused)
        assert reply.refusal.text.template.template == _NO_KEY_TEXT

    def test_action_with_hidden_failure_is_listed_as_doable(self) -> None:
        """誰にも見えない陣営の所属を前提にする操作 (人狼と遠吠えする) は、相手が仲間でない carol でもできるに出る。試すと、伏せた理由で断られる。"""
        mine = _Mine(person_interactions=(_HOWL_WITH,))
        toward_carol = PersonInteractionAttempt(_ALICE, _CAROL, _HOWL_WITH, ChosenArguments())

        actions = mine.lists()
        reply = mine.tries(toward_carol)

        assert [a for a in _doable(actions) if isinstance(a, PersonInteractionAttempt)] == [
            toward_carol,
            PersonInteractionAttempt(_ALICE, _BOB, _HOWL_WITH, ChosenArguments()),
        ]
        assert isinstance(reply, ActionRefused)
        assert reply.refusal.text.template.template != _NOT_A_WOLF_TEXT

    def test_interaction_needing_words_is_listed_with_arguments_not_chosen(self) -> None:
        """文の引数がある操作 (刻む) は、引数をまだ選んでいない試みとして、できるに出る。"""
        mine = _Mine(object_interactions=(_CARVE,))
        door = mine.design.nouns.object_of(_DOOR.object_id)

        actions = mine.lists()

        assert [a for a in _doable(actions) if isinstance(a, ObjectInteractionAttempt)] == [
            ObjectInteractionAttempt(_ALICE, door, _CARVE, ArgumentsNotChosen())
        ]

    def test_interaction_awaiting_its_code_is_doable_while_the_door_is_closed(self) -> None:
        """「扉が開いていない」かつ「番号が 1907」を前提にする操作は、扉が閉じているあいだ、番号を読まずにできるに出る。"""
        mine = _Mine(object_interactions=(_OPEN_WITH_CODE,))
        door = mine.design.nouns.object_of(_DOOR.object_id)

        actions = mine.lists()

        assert ObjectInteractionAttempt(_ALICE, door, _OPEN_WITH_CODE, ArgumentsNotChosen()) in _doable(actions)

    def test_interaction_awaiting_its_code_is_not_now_once_the_door_is_open(self) -> None:
        """扉が開いたあとは、番号が分からなくても前提の前半が成り立たないので、作者の文を理由にできないに出る。"""
        mine = _Mine(object_interactions=(_OPEN_WITH_CODE,))
        mine.open_door()
        door = mine.design.nouns.object_of(_DOOR.object_id)
        unworded = ObjectInteractionAttempt(_ALICE, door, _OPEN_WITH_CODE, ArgumentsNotChosen())

        actions = mine.lists()

        assert unworded in _not_now(actions)
        assert _reason_of(actions, unworded) == _ALREADY_OPEN_TEXT

    def test_interaction_with_arguments_not_chosen_cannot_take_effect(self) -> None:
        """引数をまだ選んでいない試みを試すと、世界を変えずに ArgumentsNotChosenException を投げる。"""
        mine = _Mine(object_interactions=(_OPEN_WITH_CODE,))
        door = mine.design.nouns.object_of(_DOOR.object_id)

        with pytest.raises(ArgumentsNotChosenException):
            mine.tries(ObjectInteractionAttempt(_ALICE, door, _OPEN_WITH_CODE, ArgumentsNotChosen()))

    def test_dark_mine_hides_ground_items_and_unidentified_people(self) -> None:
        """暗い坑道では、地面のロープを拾う、誰か分からない bob の介抱、carol へ渡す、は候補に出ない。暗がりで見える扉の操作は出る。"""
        mine = _Mine(Lighting.DARK)

        attempts = [action.attempt for action in mine.lists()]

        assert [a for a in attempts if isinstance(a, GroundItemPickupAttempt | TendAttempt | ItemHandOverAttempt)] == []
        assert len([a for a in attempts if isinstance(a, ObjectInteractionAttempt)]) == 2

    def test_dark_mine_offers_only_interactions_reaching_the_unseen_toward_someone_in_the_dark(self) -> None:
        """暗い坑道に誰か分からない人がいると、人への操作は reaches_unseen の肩を叩くだけが、SomeoneInTheDark に 1 件出る。"""
        mine = _Mine(Lighting.DARK, person_interactions=(_TAP, _WAVE))

        attempts = [a.attempt for a in mine.lists() if isinstance(a.attempt, PersonInteractionAttempt)]

        assert attempts == [PersonInteractionAttempt(_ALICE, SomeoneInTheDark(), _TAP, ChosenArguments())]

    def test_someone_in_the_dark_is_judged_by_common_rules_only(self) -> None:
        """暗がりの誰かへの操作は、行為ごとの前提 (鍵が要る) を満たしていなくてもできるに出る。相手を選ばないので、相手を引くくじも進まない。"""
        listed, untouched = (_Mine(Lighting.DARK, person_interactions=(_GREET_BY_KEY,)) for _ in range(2))

        actions = listed.lists()

        assert [a for a in _doable(actions) if isinstance(a, PersonInteractionAttempt)] == [
            PersonInteractionAttempt(_ALICE, SomeoneInTheDark(), _GREET_BY_KEY, ChosenArguments())
        ]
        assert listed.next_fraction() == untouched.next_fraction()

    def test_pitch_dark_mine_offers_nothing_toward_people_or_the_ground(self) -> None:
        """真っ暗な坑道では人がいることも分からず、介抱・渡す・人への操作・暗がりの誰かへの操作と、地面のロープを拾うは出ない。"""
        mine = _Mine(Lighting.PITCH_DARK, person_interactions=(_TAP,))

        attempts = [action.attempt for action in mine.lists()]

        assert [
            a
            for a in attempts
            if isinstance(a, TendAttempt | ItemHandOverAttempt | PersonInteractionAttempt | GroundItemPickupAttempt)
        ] == []

    def test_world_without_tending_offers_no_tending(self) -> None:
        """介抱の規則が無い世界 (NoTending) では、倒れた bob が見えていても介抱は候補に出ない。"""
        mine = _Mine(tending=NoTending())

        attempts = [action.attempt for action in mine.lists()]

        assert [a for a in attempts if isinstance(a, TendAttempt)] == []

    def test_person_in_a_section_may_leave_it_but_not_enter_it_again(self) -> None:
        """トロッコに乗っている alice には、トロッコから降りるが出て、乗るは出ない。"""
        mine = _Mine()
        mine.enter_cart()
        cart = mine.design.section_access(_CART.section_id)

        attempts = [action.attempt for action in mine.lists()]

        assert LeaveSectionAttempt(_ALICE, cart) in attempts
        assert EnterSectionAttempt(_ALICE, cart) not in attempts

    def test_person_who_left_the_world_can_do_nothing(self) -> None:
        """結末が「救出」に決まって世界から外れた alice には、明るい坑道にいたことに関わらず、できる行為が 1 つも無い。"""
        mine = _Mine()
        mine.scope.run(_rescue_alice)

        assert _doable(mine.lists()) == []

    def test_speech_without_content_cannot_take_effect(self) -> None:
        """中身をまだ書いていない発話を試すと、世界を変える前に ArgumentsNotChosenException を投げる。"""
        mine = _Mine()

        with pytest.raises(ArgumentsNotChosenException):
            Speak(mine.carry_out)(SpeakCommand(SpeechAttempt(_ALICE, OrdinaryVoice(), _UNWORDED)))

    def test_busy_person_can_only_speak_and_introduce_self(self) -> None:
        """行っている最中の alice は、話すことと名乗ることだけができるに分かれ、ほかの行為はどれも共通の決まり Busy の断りの文でできないに分かれる。"""
        mine = _Mine()
        mine.keep_alice_busy()

        actions = mine.lists()

        assert _doable(actions) == [
            SpeechAttempt(_ALICE, OrdinaryVoice(), _UNWORDED),
            SpeechAttempt(_ALICE, Shout(), _UNWORDED),
            SpeechAttempt(_ALICE, Whisper(_CAROL), _UNWORDED),
            SpeechAttempt(_ALICE, OrdinaryVoice(_CAROL), _UNWORDED),
            SpeechAttempt(_ALICE, Shout(_CAROL), _UNWORDED),
            IntroductionAttempt(_ALICE),
        ]
        assert {_reason_of(actions, attempt) for attempt in _not_now(actions)} == {"BUSY のためできない。"}

    def test_dark_mine_offers_no_whisper_to_unidentified_people(self) -> None:
        """暗い坑道では、誰か分からない人にはささやけず、ふつうの声で話すと叫ぶだけが出る。"""
        mine = _Mine(Lighting.DARK)

        speeches = [a for a in _doable(mine.lists()) if isinstance(a, SpeechAttempt)]

        assert speeches == [
            SpeechAttempt(_ALICE, OrdinaryVoice(), _UNWORDED),
            SpeechAttempt(_ALICE, Shout(), _UNWORDED),
        ]


_GRAB = replace(
    pull_lever((ArgumentDeclaration(ArgumentName("loot"), ItemArgument(writes=DisplayName("品物の名前"))),)),
    interaction_id=InteractionId("grab"),
    display_label=DisplayName("持ち物をつかむ"),
    effect=MoveItemEffect(Target(), Actor(), ItemByArgument(ArgumentName("loot"), Anywhere())),
)
_HAND_IN = replace(_GRAB, effect=MoveItemEffect(Actor(), Actor(), ItemByArgument(ArgumentName("loot"), Anywhere())))


class TestOfferedActions:
    """行為の試みが、どの行動の選択肢の、どの候補の道筋に当たるかを、alice に見えている名前で返すことを保証する。"""

    def test_travel_is_offered_as_travel_to_with_the_destination_name(self) -> None:
        """外への移動は「行く」の、行き先「outside」の道筋になる。"""
        mine = _Mine()
        outside = mine.design.nouns.spot_of(spot("outside").spot_id)

        offered = mine.offered(TravelAttempt(_ALICE, outside))

        assert offered == OfferedAction(ActionChoiceKind.TRAVEL_TO, (OfferedStep(DESTINATION, DisplayName("outside")),))

    def test_whisper_is_offered_with_the_listener_as_seen_and_free_content(self) -> None:
        """carol へのささやきは「話す」の、届け方「ささやく」→ 相手 carol (alice に見えている人の印) の道筋で、中身を自由に書く。"""
        mine = _Mine()

        offered = mine.offered(SpeechAttempt(_ALICE, Whisper(_CAROL), _UNWORDED))

        assert offered == OfferedAction(
            ActionChoiceKind.SPEAK,
            (OfferedStep(REACH, DisplayName("ささやく")), OfferedStep(LISTENER, mine.ref_of(_CAROL))),
            (OfferedFreeText(CONTENT),),
        )

    def test_object_interaction_offers_its_label_and_text_arguments(self) -> None:
        """扉を刻む操作は「操作する」の、相手「door」→ 操作の表示名の道筋で、引数 words を自由に書く。"""
        mine = _Mine(object_interactions=(_CARVE,))
        door = mine.design.nouns.object_of(_DOOR.object_id)

        offered = mine.offered(ObjectInteractionAttempt(_ALICE, door, _CARVE, ArgumentsNotChosen()))

        assert offered == OfferedAction(
            ActionChoiceKind.INTERACT,
            (OfferedStep(INTERACTION_TARGET, DisplayName("door")), OfferedStep(HOW, _CARVE.display_label)),
            (OfferedFreeText(OfferedValue("words", "書く言葉"), writes=DisplayName("書く言葉")),),
        )

    def test_carried_item_is_a_target_that_remembers_which_item_it_is(self) -> None:
        """ランプを磨く操作は、相手の候補がランプの品名で、どの品物かを数えるために品物の印を持つ。"""
        mine = _Mine()
        lamp = mine.lamp()

        offered = mine.offered(CarriedItemInteractionAttempt(_ALICE, lamp, _RUB, ChosenArguments()))

        assert offered.steps == (
            OfferedStep(INTERACTION_TARGET, DisplayName("lamp"), lamp),
            OfferedStep(HOW, _RUB.display_label),
        )

    def test_item_argument_of_an_object_interaction_offers_the_actors_items(self) -> None:
        """行う人 (alice) が手放す、物への操作の品物の引数は、alice の持ち物 (ランプと石) を候補にする。"""
        mine = _Mine(object_interactions=(_HAND_IN,))
        door, lamp, rock = mine.design.nouns.object_of(_DOOR.object_id), mine.lamp(), mine.rock()
        loot = OfferedValue("loot", "品物の名前")

        offered = mine.offered(ObjectInteractionAttempt(_ALICE, door, _HAND_IN, ArgumentsNotChosen()))

        assert offered.inputs == (
            OfferedItemPick(
                loot,
                (OfferedStep(loot, DisplayName("lamp"), lamp), OfferedStep(loot, DisplayName("rock"), rock)),
                DisplayName("品物の名前"),
            ),
        )

    def test_item_argument_of_a_person_interaction_offers_the_items_seen_on_the_target(self) -> None:
        """相手が手放す操作の品物の引数は、相手に見えている持ち物だけを候補にする。"""
        mine = _Mine(person_interactions=(_GRAB,))
        rock = mine.rock()
        loot = OfferedValue("loot", "品物の名前")

        offered = mine.offered(PersonInteractionAttempt(_ALICE, _CAROL, _GRAB, ArgumentsNotChosen()), {_CAROL: (rock,)})

        assert offered.inputs == (
            OfferedItemPick(loot, (OfferedStep(loot, DisplayName("rock"), rock),), DisplayName("品物の名前")),
        )

    def test_someone_in_the_dark_is_offered_by_a_fixed_label(self) -> None:
        """暗がりの誰かへの操作は、相手の候補が「暗がりの誰か」になる。"""
        mine = _Mine(Lighting.DARK, person_interactions=(_TAP,))

        offered = mine.offered(PersonInteractionAttempt(_ALICE, SomeoneInTheDark(), _TAP, ChosenArguments()))

        assert offered.steps[0] == OfferedStep(INTERACTION_TARGET, DisplayName("暗がりの誰か"))

    def test_someone_in_the_dark_offers_no_items_for_an_item_argument(self) -> None:
        """暗がりの誰かが手放す操作は、相手の持ち物が見えないので品物の候補が無い。"""
        mine = _Mine(Lighting.DARK, person_interactions=(replace(_GRAB, reaches_unseen=True),))
        grab = replace(_GRAB, reaches_unseen=True)
        loot = OfferedValue("loot", "品物の名前")

        offered = mine.offered(PersonInteractionAttempt(_ALICE, SomeoneInTheDark(), grab, ArgumentsNotChosen()))

        assert offered.inputs == (OfferedItemPick(loot, (), DisplayName("品物の名前")),)

    def test_hand_over_of_several_items_is_not_offered(self) -> None:
        """2 つの品物を一度に渡す試みは、行動の選択肢に当たらないので SeveralItemsNotOfferedException を投げる。"""
        mine = _Mine()

        with pytest.raises(SeveralItemsNotOfferedException):
            mine.offered(ItemHandOverAttempt(_ALICE, _CAROL, (mine.lamp(), mine.rock())))

    def test_listening_is_neither_listed_nor_offered(self) -> None:
        """耳を澄ます試みは明るい坑道の一覧に出ず、行動の選択肢にしようとすると ActionNotOfferedException を投げる (#2305 まで)。"""
        mine = _Mine()

        listed = [type(available.attempt) for available in mine.lists()]

        assert ListeningAttempt not in listed
        with pytest.raises(ActionNotOfferedException):
            mine.offered(ListeningAttempt(_ALICE))

    def test_every_listed_attempt_is_offered_as_the_choice_of_the_d2226_table(self) -> None:
        """明るい坑道とトロッコの中で一覧に出るどの試みも、D2226 の 4 節の表どおりの行動の選択肢と、最初の値の名前で返る。"""
        expected: dict[type, tuple[ActionChoiceKind, str | None]] = {
            SpotSearchAttempt: (ActionChoiceKind.EXPLORE, None),
            WaitAttempt: (ActionChoiceKind.WAIT, None),
            SpeechAttempt: (ActionChoiceKind.SPEAK, "reach"),
            IntroductionAttempt: (ActionChoiceKind.INTRODUCE_SELF, None),
            TravelAttempt: (ActionChoiceKind.TRAVEL_TO, "destination"),
            GroundItemPickupAttempt: (ActionChoiceKind.PICKUP_ITEM, "item"),
            ItemDropAttempt: (ActionChoiceKind.DROP_ITEM, "item"),
            HoldItemAttempt: (ActionChoiceKind.HOLD_ITEM, "item"),
            PutAwayItemAttempt: (ActionChoiceKind.PUT_AWAY_ITEM, "item"),
            ItemUseAttempt: (ActionChoiceKind.USE_ITEM, "item"),
            TendAttempt: (ActionChoiceKind.TEND_TO_PLAYER, "target"),
            ItemHandOverAttempt: (ActionChoiceKind.GIVE_ITEM, "to"),
            EnterSectionAttempt: (ActionChoiceKind.SET_SUB_LOCATION, "move"),
            LeaveSectionAttempt: (ActionChoiceKind.SET_SUB_LOCATION, "move"),
            ObjectInteractionAttempt: (ActionChoiceKind.INTERACT, "target"),
            CarriedItemInteractionAttempt: (ActionChoiceKind.INTERACT, "target"),
            PersonInteractionAttempt: (ActionChoiceKind.INTERACT, "target"),
        }
        outside, in_cart = _Mine(), _Mine()
        in_cart.enter_cart()
        listed = [(mine, a.attempt) for mine in (outside, in_cart) for a in mine.lists()]

        offered = {
            type(attempt): (o.kind, o.steps[0].value.name if o.steps else None)
            for mine, attempt in listed
            for o in (mine.offered(attempt),)
        }

        assert offered == expected

    def test_each_item_choice_names_the_item_and_remembers_it(self) -> None:
        """使う・置く・手に持つ・しまうは、どれも品物の段に品名と品物の印を持つ。"""
        mine = _Mine()
        lamp, rock = mine.lamp(), mine.rock()

        steps = [
            mine.offered(attempt).steps
            for attempt in (
                ItemUseAttempt(_ALICE, lamp),
                ItemDropAttempt(_ALICE, rock),
                HoldItemAttempt(_ALICE, rock),
                PutAwayItemAttempt(_ALICE, lamp),
            )
        ]

        assert steps == [
            (OfferedStep(ITEM, DisplayName("lamp"), lamp),),
            (OfferedStep(ITEM, DisplayName("rock"), rock),),
            (OfferedStep(ITEM, DisplayName("rock"), rock),),
            (OfferedStep(ITEM, DisplayName("lamp"), lamp),),
        ]

    def test_hand_over_is_offered_as_recipient_then_item(self) -> None:
        """carol へランプを渡すは、渡す相手 carol (alice に見えている人の印) → ランプの道筋になる。"""
        mine = _Mine()
        lamp = mine.lamp()

        offered = mine.offered(ItemHandOverAttempt(_ALICE, _CAROL, (lamp,)))

        assert offered.steps == (
            OfferedStep(RECIPIENT, mine.ref_of(_CAROL)),
            OfferedStep(ITEM, DisplayName("lamp"), lamp),
        )

    def test_section_entry_and_exit_offer_the_authors_labels(self) -> None:
        """トロッコに乗る・降りるは、作者が書いた「乗り込む」「降りる」を出入りの候補にし、並べるときの頭に区画の名前を添える。"""
        mine = _Mine()
        cart = mine.design.section_access(_CART.section_id)

        entry = mine.offered(EnterSectionAttempt(_ALICE, cart))
        exit_ = mine.offered(LeaveSectionAttempt(_ALICE, cart))

        assert entry.steps == (OfferedStep(SECTION_MOVE, DisplayName("乗り込む"), shown_under=_CART.name),)
        assert exit_.steps == (OfferedStep(SECTION_MOVE, DisplayName("降りる"), shown_under=_CART.name),)

    def test_ordinary_voice_and_shout_have_no_listener(self) -> None:
        """ふつうの声と叫ぶは、届け方の段だけで相手を持たず、中身を自由に書く。"""
        mine = _Mine()

        ordinary = mine.offered(SpeechAttempt(_ALICE, OrdinaryVoice(), _UNWORDED))
        shout = mine.offered(SpeechAttempt(_ALICE, Shout(), _UNWORDED))

        assert ordinary.steps == (OfferedStep(REACH, DisplayName("ふつうの声で話す")),)
        assert shout.steps == (OfferedStep(REACH, DisplayName("叫ぶ")),)
        assert ordinary.inputs == shout.inputs == (OfferedFreeText(CONTENT),)


_HARU, _NATSU, _AKI = PersonId("haru"), PersonId("natsu"), PersonId("aki")
_STAY_IN_MINE = group_decision("stay_in_mine")
_WATCH_TONIGHT = group_decision("watch_tonight")
_HOLD_THE_LAMP = replace(group_decision("hold_the_lamp"), abstain_allowed=False)


class _Village:
    """広場にハルとナツが、坑道にアキがいる。ハルからアキは見えない。「誰を坑道に残すか」「今夜の見張り」「灯りを持つ人」の 3 つの集団の決定が、この順に宣言されている。棄権を許さないのは「灯りを持つ人」だけ。"""

    def __init__(self) -> None:
        self.design = compose_world(
            nouns(
                spots=[spot("square"), spot("mine")],
                characters=[character("haru", "square"), character("natsu", "square"), character("aki", "mine")],
                group_decisions=[_STAY_IN_MINE, _WATCH_TONIGHT, _HOLD_THE_LAMP],
            ),
            group_decision_rules=[
                everyone_votes_on(decision) for decision in (_STAY_IN_MINE, _WATCH_TONIGHT, _HOLD_THE_LAMP)
            ],
            person_interactions=(_WAVE,),
            built_in_action_perceptions_=built_in_action_perceptions(),
        )
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="list_available_actions_village",
            scenario_hash="list_available_actions_village",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        self.scope = CommandScope(self.store, CommittedEventsDistributor())
        self.carry_out = CarryOutAction(self.scope, self.design)

    def open(
        self,
        decision: GroupDecisionDeclaration,
        voters: frozenset[PersonId] = frozenset({_HARU, _NATSU, _AKI}),
        choices: frozenset[PersonId] = frozenset({_HARU, _NATSU, _AKI}),
    ) -> None:
        self.scope.run(lambda session: session.aggregates().group_decision(decision).start(voters, choices))

    def withdraw_dead(self, decision: GroupDecisionDeclaration, person: PersonId) -> None:
        self.scope.run(
            lambda session: session.aggregates().group_decision(decision).withdraw_person(person, Dead(died_at=_NOW))
        )

    def lists(self, person: PersonId = _HARU) -> tuple[AvailableAction, ...]:
        return ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person)).actions

    def hides(self) -> tuple[HiddenAction, ...]:
        return ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(_HARU)).hidden

    def offered(self, attempt: ActionAttempt) -> tuple[OfferedAction, PersonRef]:
        session = self.store.session()
        facts = session.facts()
        people = WorldPerceptionSenses(facts).view_for(_HARU)
        offered = attempt.offered_as(ChoiceWording(_HARU, self.design, facts, people, {}))
        natsu = people.ref_of(_NATSU)
        session.roll_back()
        return offered, natsu

    def chosen(
        self, *, abstain_first: bool = False, **arguments: JsonValue
    ) -> ChosenActionAttempts | MisfitChosenAction:
        available = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(_HARU))
        session = self.store.session()
        facts = session.facts()
        for person, name in ((_HARU, "ハル"), (_NATSU, "ナツ"), (_AKI, "アキ")):
            session.people_register().name(person, DisplayName(name))
        wording = ChoiceWording.for_person(_HARU, facts, self.design)
        natsu = wording.person(_NATSU)
        given = {k: ({"person": natsu.handle.value} if v == "ナツ" else v) for k, v in arguments.items()}
        offers = tuple((action.attempt, action.attempt.offered_as(wording)) for action in available.actions)
        if abstain_first:
            offers = tuple(sorted(offers, key=lambda offer: len(offer[1].steps)))
        hidden = tuple((action, action.attempt.offered_as(wording)) for action in available.hidden)
        chosen = ChosenActionReading(_HARU, offers, wording, hidden=hidden).attempts_for(
            AgentMove(call_id="c1", tool_name="vote", arguments=FrozenJsonObject(given))
        )
        session.roll_back()
        return chosen

    def votes(self, attempt: GroupDecisionBallotAttempt) -> ActionReply:
        return CastBallot(self.carry_out)(CastBallotCommand(attempt))

    def votes_and_waits_it_out(self, attempt: GroupDecisionBallotAttempt) -> None:
        self.votes(attempt)
        for _ in range(self.design.world_rules.action_durations[ActionKind.CAST_BALLOT].value):
            self.scope.run(lambda session: session.clock().advance(self.design.day_night))


def _ballots(actions: tuple[AvailableAction, ...]) -> list[AvailableAction]:
    return [action for action in actions if isinstance(action.attempt, GroupDecisionBallotAttempt)]


def _ballot(decision: GroupDecisionDeclaration, choice: VoteFor | Abstain) -> GroupDecisionBallotAttempt:
    return GroupDecisionBallotAttempt(_HARU, decision, choice)


_EVERY_BALLOT_OF_HARU = [
    _ballot(_STAY_IN_MINE, VoteFor(_HARU)),
    _ballot(_STAY_IN_MINE, VoteFor(_NATSU)),
    _ballot(_STAY_IN_MINE, VoteFor(_AKI)),
    _ballot(_STAY_IN_MINE, Abstain()),
]


class TestListAvailableBallots:
    """ListAvailableActions が、開いている集団の決定の票を投票する人に並べ、GroupDecision と同じ判断でできる・できないに分ける挙動を保証する。"""

    def test_voter_lists_vote_for_every_choice_including_self_then_abstain(self) -> None:
        """「誰を坑道に残すか」が開いていると、ハルの一覧には、ハル・ナツと、場面に見えないアキへの票と棄権が人の宣言の順にできるで並び、人への操作より後に置かれる。"""
        village = _Village()
        village.open(_STAY_IN_MINE)

        actions = village.lists()

        assert [action.attempt for action in _ballots(actions)] == _EVERY_BALLOT_OF_HARU
        assert all(isinstance(action.standing, Doable) for action in _ballots(actions))
        kinds = [type(action.attempt) for action in actions]
        assert kinds.index(GroupDecisionBallotAttempt) > max(
            index for index, kind in enumerate(kinds) if kind is PersonInteractionAttempt
        )

    def test_every_doable_ballot_goes_through_when_tried(self) -> None:
        """2 つの決定が開いているとき、ハルのできるに分けた票は、1 つずつ新しい村で試すと、どれも断られずに通る。"""
        doable = [a for a in _doable(_opened_both().lists()) if isinstance(a, GroupDecisionBallotAttempt)]

        replies = [(attempt, _opened_both().votes(attempt)) for attempt in doable]

        assert [(attempt, reply) for attempt, reply in replies if not isinstance(reply, ActionDone)] == []
        assert len(replies) == 8

    def test_person_not_voting_finds_no_ballot(self) -> None:
        """投票する人がハルとナツだけの決定では、アキの一覧に票は 1 つも出ない。"""
        village = _Village()
        village.open(_STAY_IN_MINE, voters=frozenset({_HARU, _NATSU}))

        assert _ballots(village.lists(_AKI)) == []

    def test_voter_who_has_cast_finds_no_ballot_listed_even_while_busy(self) -> None:
        """ナツに投票したハルの一覧には、手がふさがっているあいだも空いたあとも、票が「できない」としても並ばない (#2699)。"""
        village = _Village()
        village.open(_STAY_IN_MINE)
        village.votes(_ballot(_STAY_IN_MINE, VoteFor(_NATSU)))

        while_busy = village.lists()
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, VoteFor(_NATSU)))

        assert _ballots(while_busy) == _ballots(village.lists()) == []

    @pytest.mark.parametrize("choice", ["ナツ", "カイト", None], ids=["person", "no_such_person", "left_out"])
    def test_voting_again_is_answered_first_with_the_ballot_already_cast(self, choice: str | None) -> None:
        """ナツに投票したハルがもう一度同じ決めごとに投票すると、選び先が人でも、いない人でも、省いても、選べる候補を並べず、票を入れ終えたことだけを答える (#2572、#2699)。"""
        village = _Village()
        village.open(_STAY_IN_MINE)
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, VoteFor(_NATSU)))

        chosen = village.chosen(decision=_STAY_IN_MINE.name.text, choice=choice)
        reply = village.votes(_ballot(_STAY_IN_MINE, Abstain()))

        assert isinstance(reply, ActionRefused)
        assert isinstance(chosen, MisfitChosenAction)
        assert chosen.text == reply.refusal.text.template.template

    def test_voting_again_with_another_decision_open_points_to_that_one(self) -> None:
        """2 つの決めごとが開いていて片方にだけ投票したハルには、もう片方の票だけが並ぶ。投票し終えたほうを選ぶと、票を入れ終えたことの後に、選べる決めごととしてもう片方の名前を言う (#2699)。"""
        village = _opened_both()
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, Abstain()))

        listed = _ballots(village.lists())
        chosen = village.chosen(decision=_STAY_IN_MINE.name.text, choice="ナツ")
        reply = village.votes(_ballot(_STAY_IN_MINE, Abstain()))

        assert [action.attempt for action in listed] == [
            _ballot(_WATCH_TONIGHT, ballot.choice) for ballot in _EVERY_BALLOT_OF_HARU
        ]
        assert isinstance(reply, ActionRefused)
        assert isinstance(chosen, MisfitChosenAction)
        assert chosen.text == (
            f"{reply.refusal.text.template.template}「決めごと」に選べるのは「{_WATCH_TONIGHT.name.text}」。"
        )

    def test_wrong_choice_in_the_decision_still_open_does_not_say_already_cast(self) -> None:
        """片方の決めごとに票を入れ終えたハルが、まだ入れていないほうの選び先を書き違えると、その選び先に選べる人を言い、もう票を入れたとは言わない (#2699)。"""
        village = _opened_both()
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, Abstain()))
        already_cast = village.votes(_ballot(_STAY_IN_MINE, Abstain()))

        chosen = village.chosen(decision=_WATCH_TONIGHT.name.text, choice="いない人")

        assert isinstance(already_cast, ActionRefused)
        assert isinstance(chosen, MisfitChosenAction)
        assert already_cast.refusal.text.template.template not in str(chosen.text)
        assert "選び先" in str(chosen.text)

    def test_voter_who_has_cast_is_refused_because_of_that_when_tried(self) -> None:
        """ナツに投票したハルがもう一度投じると、票を入れ終えたことで断られ、その文は伏せた票の理由と同じ。"""
        village = _Village()
        village.open(_STAY_IN_MINE)
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, VoteFor(_NATSU)))

        hidden = village.hides()
        reply = village.votes(_ballot(_STAY_IN_MINE, Abstain()))

        assert [action.attempt for action in hidden] == _EVERY_BALLOT_OF_HARU
        assert isinstance(reply, ActionRefused)
        assert isinstance(reply.refusal.reason, WorldStateRefusal)
        assert all(action.reason == reply.refusal.text for action in hidden)

    def test_dead_choice_vanishes_and_the_returned_voter_may_vote_again(self) -> None:
        """アキに投票したあとでアキが死ぬと、ハルの一覧からアキへの票が消え、戻った票でハル・ナツへの票と棄権ができるで並ぶ。"""
        village = _Village()
        village.open(_STAY_IN_MINE)
        village.votes_and_waits_it_out(_ballot(_STAY_IN_MINE, VoteFor(_AKI)))
        village.withdraw_dead(_STAY_IN_MINE, _AKI)

        actions = village.lists()

        assert [a.attempt for a in _ballots(actions) if isinstance(a.standing, Doable)] == [
            _ballot(_STAY_IN_MINE, VoteFor(_HARU)),
            _ballot(_STAY_IN_MINE, VoteFor(_NATSU)),
            _ballot(_STAY_IN_MINE, Abstain()),
        ]
        assert _not_now(tuple(_ballots(actions))) == []

    def test_ballot_is_offered_as_decision_then_choice(self) -> None:
        """ナツへの票は「投票する」の、決めごとの名前 → ナツ (ハルに見えている人の印) の道筋になる。"""
        village = _Village()

        for_natsu, natsu = village.offered(_ballot(_STAY_IN_MINE, VoteFor(_NATSU)))

        decision = OfferedStep(DECISION, _STAY_IN_MINE.name)
        assert for_natsu == OfferedAction(ActionChoiceKind.VOTE, (decision, OfferedStep(BALLOT, natsu)))

    def test_abstaining_is_offered_as_the_decision_alone_meaning_abstain_when_choice_is_left_out(self) -> None:
        """棄権は、選び先の段を持たず決めごとだけの道筋で、選び先を省いたときの意味「棄権」を持つ。「棄権する」という選び先は無い。"""
        village = _Village()

        abstain, _ = village.offered(_ballot(_STAY_IN_MINE, Abstain()))

        assert abstain == OfferedAction(
            ActionChoiceKind.VOTE, (OfferedStep(DECISION, _STAY_IN_MINE.name),), ends_early_as=DisplayName("棄権")
        )

    def test_vote_without_a_choice_is_read_as_abstaining(self) -> None:
        """「誰を坑道に残すか」だけを書いて選び先を省くと、棄権の票として読む。"""
        village = _Village()
        village.open(_STAY_IN_MINE)

        chosen = village.chosen(decision=_STAY_IN_MINE.name.text)

        assert isinstance(chosen, ChosenActionAttempts)
        assert chosen.main == _ballot(_STAY_IN_MINE, Abstain())

    @pytest.mark.parametrize("written", ["棄権", "棄権する", "なし", "カイト"])
    def test_vote_for_a_choice_not_offered_is_refused_telling_that_leaving_it_out_abstains(self, written: str) -> None:
        """棄権できる決めごとの選び先に、候補に無い文字を書くと、棄権の票にはせず、選べる人を見えている呼び名で並べたあとに「(choice を省くと棄権)」を添えて断る。「棄権」でも「なし」でもいない人の名前でも同じ文で、書いた文字は断りの文にも [行動] の要約にも戻さない。"""
        village = _Village()
        village.open(_STAY_IN_MINE)

        chosen = village.chosen(decision=_STAY_IN_MINE.name.text, choice=written)

        assert isinstance(chosen, MisfitChosenAction) and isinstance(chosen.text, TextWithPeople)
        assert text_naming_people(chosen.text) == (
            "「選び先」に選んだ人は選べなかった。"
            "「選び先」に選べるのは「ハル」「natsu の見た目」「aki の見た目」 (choice を省くと棄権)。"
        )
        assert chosen.summary == f"「投票する」で「{_STAY_IN_MINE.name.text}」を選んだ"

    def test_vote_for_a_choice_not_offered_says_nothing_of_leaving_it_out_when_abstaining_is_not_allowed(self) -> None:
        """棄権できる決めごとも開いているとき、棄権できない決めごとの選び先に「棄権」と書くと、選べる人だけを並べて断り、choice を省けるとは言わない。"""
        village = _Village()
        village.open(_STAY_IN_MINE)
        village.open(_HOLD_THE_LAMP)

        chosen = village.chosen(decision=_HOLD_THE_LAMP.name.text, choice="棄権")

        assert isinstance(chosen, MisfitChosenAction) and isinstance(chosen.text, TextWithPeople)
        assert text_naming_people(chosen.text) == (
            "「選び先」に選んだ人は選べなかった。「選び先」に選べるのは「ハル」「natsu の見た目」「aki の見た目」。"
        )

    def test_vote_in_a_decision_left_without_choices_is_told_how_to_abstain_there(self) -> None:
        """候補のアキが死んで選び先がいなくなった決めごとと、候補のいる別の決めごとが開いているとき、前者の選び先に「カイト」と書くと、その決めごとを選び違えたとは言わず、選び先に選べる人がいないことと、choice を省けば棄権になることを案内する。"""
        village = _Village()
        village.open(_STAY_IN_MINE, choices=frozenset({_AKI}))
        village.open(_WATCH_TONIGHT)
        village.withdraw_dead(_STAY_IN_MINE, _AKI)

        chosen = village.chosen(decision=_STAY_IN_MINE.name.text, choice="カイト")

        assert isinstance(chosen, MisfitChosenAction)
        assert chosen.text == "「選び先」に選べるのは (なし) (choice を省くと棄権)。"

    @pytest.mark.parametrize("left_out", [None, "", " "])
    def test_vote_with_a_blank_choice_is_read_as_abstaining(self, left_out: JsonValue) -> None:
        """選び先を null や空の文字で送っても、省いたのと同じく棄権の票として読む。"""
        village = _Village()
        village.open(_STAY_IN_MINE)

        chosen = village.chosen(decision=_STAY_IN_MINE.name.text, choice=left_out)

        assert isinstance(chosen, ChosenActionAttempts)
        assert chosen.main == _ballot(_STAY_IN_MINE, Abstain())

    def test_vote_with_a_choice_is_read_as_a_vote_for_that_person_not_as_abstaining(self) -> None:
        """棄権が人への票より先に並んでいても、選び先にナツを書けば、決めごとだけで当たる棄権ではなく、ナツへの票として読む。"""
        village = _Village()
        village.open(_STAY_IN_MINE)

        chosen = village.chosen(abstain_first=True, decision=_STAY_IN_MINE.name.text, choice="ナツ")

        assert isinstance(chosen, ChosenActionAttempts)
        assert chosen.main == _ballot(_STAY_IN_MINE, VoteFor(_NATSU))

    def test_ballots_of_several_open_decisions_follow_declaration_order(self) -> None:
        """今夜の見張りを先に開いても、ハルの一覧は宣言の順に「誰を坑道に残すか」の票 4 つ、次に「今夜の見張り」の票 4 つと並ぶ。"""
        village = _Village()
        village.open(_WATCH_TONIGHT)
        village.open(_STAY_IN_MINE)

        attempts = [action.attempt for action in _ballots(village.lists())]

        assert attempts == [
            *_EVERY_BALLOT_OF_HARU,
            *(_ballot(_WATCH_TONIGHT, ballot.choice) for ballot in _EVERY_BALLOT_OF_HARU),
        ]


def _opened_both() -> _Village:
    village = _Village()
    village.open(_STAY_IN_MINE)
    village.open(_WATCH_TONIGHT)
    return village
