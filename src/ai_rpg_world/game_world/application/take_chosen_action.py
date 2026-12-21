from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol, final

from typing_extensions import Self

from ai_rpg_world.being.contract import AgentMove, Observation, ObservedTime, OccurrenceOrder, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionReply
from ai_rpg_world.game_world.application.action.attack_monster import AttackMonster, AttackMonsterCommand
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
from ai_rpg_world.game_world.application.action.listen import Listen, ListenCommand
from ai_rpg_world.game_world.application.action.pick_up_ground_item import PickUpGroundItem, PickUpGroundItemCommand
from ai_rpg_world.game_world.application.action.put_away_item import PutAwayItem, PutAwayItemCommand
from ai_rpg_world.game_world.application.action.search_spot import SearchSpot, SearchSpotCommand
from ai_rpg_world.game_world.application.action.speak import Speak, SpeakCommand
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.action.tend_fallen_person import TendFallenPerson, TendFallenPersonCommand
from ai_rpg_world.game_world.application.action.use_item import UseItem, UseItemCommand
from ai_rpg_world.game_world.application.action.wait import Wait, WaitCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.list_available_actions import ListAvailableActions
from ai_rpg_world.game_world.application.observation_exit import own_action_observation, text_with_people
from ai_rpg_world.game_world.application.settle_world_conditions import (
    SettleWorldConditions,
    SettleWorldConditionsCommand,
)
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    AttackMonsterAttempt,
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
)
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.people_as_seen import PeopleAsSeen
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.domain.value_object.world_tick import WorldTick


@final
@dataclass(frozen=True)
class TurnGuidance:
    person: PersonId
    text: str | TextWithPeople
    summary: str
    at: WorldTick
    warnings: tuple[str, ...] = ()
    said: tuple[TextAboutPeople, ...] = ()

    def was_waiting(self) -> bool:
        return False

    def succeeded(self) -> bool:
        return False

    def actor(self) -> PersonId:
        return self.person

    def noticed_for_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> Observation | None:
        return own_action_observation(self.text, time, order)

    def summary_for_actor(self, view: PeopleAsSeen) -> str:
        return self.summary

    def warned(self, warnings: tuple[str, ...]) -> Self:
        return replace(self, warnings=warnings)

    def summary_texts(self) -> tuple[TextAboutPeople, ...]:
        return ()

    def after_saying(self, said: tuple[TextAboutPeople, ...]) -> Self:
        return replace(self, said=said)

    def said_by_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(text_with_people(words.seen_by(view)), time, order) for words in self.said)

    def warnings_for_actor(self, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(warning, time, order) for warning in self.warnings)


ReplyToChosenAction = ActionReply | TurnGuidance


class MisfitChoicesReceiver(Protocol):
    def receive(self, tool_name: str) -> None: ...


@final
class _MisfitChoicesNotCounted:
    def receive(self, tool_name: str) -> None:
        pass


MISFIT_CHOICES_NOT_COUNTED: MisfitChoicesReceiver = _MisfitChoicesNotCounted()


@final
@dataclass(frozen=True)
class TakeChosenActionCommand:
    person: PersonId
    move: AgentMove


@final
class TakeChosenAction:
    def __init__(
        self,
        scope: CommandScope,
        design: WorldDesign,
        settle: SettleWorldConditions,
        *,
        misfits: MisfitChoicesReceiver = MISFIT_CHOICES_NOT_COUNTED,
    ) -> None:
        self._scope = scope
        self._misfits = misfits
        self._design = design
        self._list = ListAvailableActions(scope, design)
        self._settle = settle
        self._carry_out = CarryOutAction(scope, design)

    def __call__(self, command: TakeChosenActionCommand) -> ReplyToChosenAction:
        chosen, now = self._scope.read(lambda facts: self._read(facts, command))
        entrances = _ActionEntrancesOf(self._settle, self._carry_out, self._design, command, now, self._misfits)
        return chosen.entered_through(entrances)

    def _read(
        self, facts: WorldFacts, command: TakeChosenActionCommand
    ) -> tuple[ChosenActionAttempts | MisfitChosenAction, WorldTick]:
        wording = ChoiceWording.for_person(command.person, facts, self._design)
        reading = ChosenActionReading.of(command.person, self._list.available_in(facts, command.person), wording)
        return reading.attempts_for(command.move), facts.now()


@final
class _ActionEntrancesOf:
    def __init__(
        self,
        settle: SettleWorldConditions,
        carry_out: CarryOutAction,
        design: WorldDesign,
        command: TakeChosenActionCommand,
        now: WorldTick,
        misfits: MisfitChoicesReceiver,
    ) -> None:
        self._settle = settle
        self._person = command.person
        self._tool_name = command.move.tool_name
        self._now = now
        self._misfits = misfits
        self._start_travel = StartTravel(carry_out, design)
        self._speak = Speak(carry_out)
        self._introduce_self = IntroduceSelf(carry_out)
        self._listen = Listen(carry_out)
        self._wait = Wait(carry_out)
        self._tend_fallen_person = TendFallenPerson(carry_out)
        self._hand_over_items = HandOverItems(carry_out)
        self._pick_up_ground_item = PickUpGroundItem(carry_out)
        self._drop_item = DropItem(carry_out)
        self._search_spot = SearchSpot(carry_out, design)
        self._use_item = UseItem(carry_out, design)
        self._enter_section = EnterSection(carry_out, design)
        self._leave_section = LeaveSection(carry_out, design)
        self._hold_item = HoldItem(carry_out)
        self._put_away_item = PutAwayItem(carry_out)
        self._cast_ballot = CastBallot(carry_out)
        self._interact_with_object = InteractWithObject(carry_out, design)
        self._interact_with_carried_item = InteractWithCarriedItem(carry_out, design)
        self._interact_with_person = InteractWithPerson(carry_out, design)
        self._attack_monster = AttackMonster(carry_out)

    def _settled(self, reply: ActionReply) -> ActionReply:
        # 断られた行為も試みの記録で世界を変えているので、確定した行為と同じく落ち着かせる
        self._settle(SettleWorldConditionsCommand(SettlingOccasion.AFTER_COMMAND))
        return reply

    def misfit(self, text: str | TextWithPeople, summary: str) -> ActionReply | TurnGuidance:
        self._misfits.receive(self._tool_name)
        return TurnGuidance(self._person, text, summary, self._now)

    def travel(self, attempt: TravelAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._start_travel(StartTravelCommand(attempt)))

    def speak(self, attempt: SpeechAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._speak(SpeakCommand(attempt)))

    def introduce_self(self, attempt: IntroductionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._introduce_self(IntroduceSelfCommand(attempt)))

    def listen(self, attempt: ListeningAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._listen(ListenCommand(attempt)))

    def wait(self, attempt: WaitAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._wait(WaitCommand(attempt)))

    def tend(self, attempt: TendAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._tend_fallen_person(TendFallenPersonCommand(attempt)))

    def hand_over(self, attempt: ItemHandOverAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._hand_over_items(HandOverItemsCommand(attempt)))

    def pick_up(self, attempt: GroundItemPickupAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._pick_up_ground_item(PickUpGroundItemCommand(attempt)))

    def drop(self, attempt: ItemDropAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._drop_item(DropItemCommand(attempt)))

    def search_spot(self, attempt: SpotSearchAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._search_spot(SearchSpotCommand(attempt)))

    def use_item(self, attempt: ItemUseAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._use_item(UseItemCommand(attempt)))

    def enter_section(self, attempt: EnterSectionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._enter_section(EnterSectionCommand(attempt)))

    def leave_section(self, attempt: LeaveSectionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._leave_section(LeaveSectionCommand(attempt)))

    def hold(self, attempt: HoldItemAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._hold_item(HoldItemCommand(attempt)))

    def put_away(self, attempt: PutAwayItemAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._put_away_item(PutAwayItemCommand(attempt)))

    def cast_ballot(self, attempt: GroupDecisionBallotAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._cast_ballot(CastBallotCommand(attempt)))

    def interact_with_object(self, attempt: ObjectInteractionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._interact_with_object(InteractWithObjectCommand(attempt)))

    def interact_with_carried_item(self, attempt: CarriedItemInteractionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._interact_with_carried_item(InteractWithCarriedItemCommand(attempt)))

    def interact_with_person(self, attempt: PersonInteractionAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._interact_with_person(InteractWithPersonCommand(attempt)))

    def attack_monster(self, attempt: AttackMonsterAttempt) -> ActionReply | TurnGuidance:
        return self._settled(self._attack_monster(AttackMonsterCommand(attempt)))
