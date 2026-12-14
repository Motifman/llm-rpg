from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.domain.declaration.progress import GroupDecisionDeclaration
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
from ai_rpg_world.game_world.domain.exception.world_progress_exception import (
    AbstainNotAllowedException,
    BallotAlreadyCastException,
    ChoiceNotInDecisionException,
    GroupDecisionAlreadyOpenException,
    GroupDecisionLeftOpenAfterEveryoneCastException,
    GroupDecisionNotOpenException,
    GroupDecisionResultNotTakenEffectException,
    NoChoicesGivenException,
    NoVotersGivenException,
    VoterNotInDecisionException,
)
from ai_rpg_world.game_world.domain.person.life_state import Alive, Dead, LifeState
from ai_rpg_world.game_world.domain.value_object import GroupDecisionId, PersonId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
    from ai_rpg_world.game_world.domain.effect.group_decision_start_notice import GroupDecisionStartNotice


@final
@dataclass(frozen=True)
class VoteFor:
    person: PersonId


@final
@dataclass(frozen=True)
class Abstain:
    pass


@final
@dataclass(frozen=True)
class Ballot:
    voter: PersonId
    choice: VoteFor | Abstain


@final
@dataclass(frozen=True)
class GroupDecisionStartedEvent(DomainEvent):
    decision_id: GroupDecisionId
    voters: frozenset[PersonId]
    choices: frozenset[PersonId]
    called_by: PersonId | NoActingPerson
    missing: frozenset[PersonId]
    notice: GroupDecisionStartNotice


@final
@dataclass(frozen=True)
class BallotCastEvent(DomainEvent):
    decision_id: GroupDecisionId
    voter: PersonId
    choice: VoteFor | Abstain
    voters: frozenset[PersonId]
    yet_to_cast: frozenset[PersonId]


@final
@dataclass(frozen=True)
class VoterWithdrawnEvent(DomainEvent):
    decision_id: GroupDecisionId
    voter: PersonId


@final
@dataclass(frozen=True)
class ChoiceWithdrawnEvent(DomainEvent):
    decision_id: GroupDecisionId
    choice: PersonId
    returned_to: frozenset[PersonId]


@final
@dataclass(frozen=True)
class GroupDecisionReachedEvent(DomainEvent):
    decision_id: GroupDecisionId
    chosen: PersonId
    ballots: frozenset[Ballot]


@final
@dataclass(frozen=True)
class GroupDecisionUnresolvedEvent(DomainEvent):
    decision_id: GroupDecisionId
    ballots: frozenset[Ballot]


@final
@dataclass(frozen=True)
class GroupDecisionResultTookEffectEvent(DomainEvent):
    decision_id: GroupDecisionId


@final
@dataclass(frozen=True)
class ChosenByVote:
    chosen: PersonId


@final
@dataclass(frozen=True)
class NoOneChosenByVote:
    pass


@final
@dataclass(frozen=True)
class NoVoteResultAwaitingEffect:
    pass


VoteResultAwaitingEffect = ChosenByVote | NoOneChosenByVote | NoVoteResultAwaitingEffect


GroupDecisionEvent = (
    GroupDecisionStartedEvent
    | BallotCastEvent
    | VoterWithdrawnEvent
    | ChoiceWithdrawnEvent
    | GroupDecisionReachedEvent
    | GroupDecisionUnresolvedEvent
    | GroupDecisionResultTookEffectEvent
)


@final
@dataclass(frozen=True)
class GroupDecisionMemento:
    decision_id: GroupDecisionId
    open: bool
    voters: frozenset[PersonId]
    choices: frozenset[PersonId]
    ballots: frozenset[Ballot]
    result_awaiting_effect: VoteResultAwaitingEffect


class GroupDecision(AggregateRoot[GroupDecisionEvent]):
    def __init__(
        self,
        declaration: GroupDecisionDeclaration,
        *,
        open: bool,
        voters: frozenset[PersonId],
        choices: frozenset[PersonId],
        ballots: frozenset[Ballot],
        result_awaiting_effect: VoteResultAwaitingEffect,
    ) -> None:
        super().__init__()
        self._decision_id = declaration.decision_id
        self._abstain_allowed = declaration.abstain_allowed
        self._open = open
        self._voters = set(voters)
        self._choices = set(choices)
        self._ballots: dict[PersonId, VoteFor | Abstain] = {}
        self._result_awaiting_effect = result_awaiting_effect
        for ballot in ballots:
            self._accept(ballot.voter, ballot.choice)
        if open:
            self._require_voters(voters)
            # 全員が入れた時点で集計して閉じるので、開いたまま全員の票がそろうことは無い。
            if self._voters <= self._ballots.keys():
                raise GroupDecisionLeftOpenAfterEveryoneCastException(
                    f"{self._decision_id} is open although every voter has cast"
                )

    @classmethod
    def not_started(cls, declaration: GroupDecisionDeclaration) -> GroupDecision:
        return cls(
            declaration,
            open=False,
            voters=frozenset(),
            choices=frozenset(),
            ballots=frozenset(),
            result_awaiting_effect=NoVoteResultAwaitingEffect(),
        )

    @classmethod
    def from_memento(cls, memento: GroupDecisionMemento, nouns: DeclaredNouns) -> GroupDecision:
        return cls(
            nouns.group_decision_of(memento.decision_id),
            open=memento.open,
            voters=memento.voters,
            choices=memento.choices,
            ballots=memento.ballots,
            result_awaiting_effect=memento.result_awaiting_effect,
        )

    @property
    def decision_id(self) -> GroupDecisionId:
        return self._decision_id

    def memento(self) -> GroupDecisionMemento:
        return GroupDecisionMemento(
            decision_id=self._decision_id,
            open=self._open,
            voters=frozenset(self._voters),
            choices=frozenset(self._choices),
            ballots=frozenset(Ballot(voter, choice) for voter, choice in self._ballots.items()),
            result_awaiting_effect=self._result_awaiting_effect,
        )

    def start(
        self,
        voters: frozenset[PersonId],
        choices: frozenset[PersonId],
        called_by: PersonId | NoActingPerson,
        missing: frozenset[PersonId],
        notice: GroupDecisionStartNotice,
    ) -> None:
        if self._open:
            raise GroupDecisionAlreadyOpenException(f"{self._decision_id} is already open")
        # 前の結果の効果を当てる前に始め直すと、前の結果が当たらないまま上書きされる
        if self.has_result_awaiting_effect():
            raise GroupDecisionResultNotTakenEffectException(
                f"{self._decision_id} is started again before its last result took effect"
            )
        self._require_voters(voters)
        if not choices:
            raise NoChoicesGivenException(f"{self._decision_id} needs at least one choice")
        self._open = True
        self._voters = set(voters)
        self._choices = set(choices)
        self._ballots = {}
        self.add_event(
            GroupDecisionStartedEvent(
                **new_event_stamp(),
                decision_id=self._decision_id,
                voters=voters,
                choices=choices,
                called_by=called_by,
                missing=missing,
                notice=notice,
            )
        )

    def cast(self, voter: PersonId, choice: VoteFor | Abstain) -> None:
        refusal = self.ballot_refusal(voter, choice)
        if refusal is not None:
            raise refusal
        self._ballots[voter] = choice
        self.add_event(
            BallotCastEvent(
                **new_event_stamp(),
                decision_id=self._decision_id,
                voter=voter,
                choice=choice,
                voters=frozenset(self._voters),
                yet_to_cast=frozenset(self._voters - self._ballots.keys()),
            )
        )
        self._tally_if_everyone_cast()

    def withdraw_voter(self, voter: PersonId) -> None:
        if not self._open or voter not in self._voters:
            return
        self._voters.remove(voter)
        self._ballots.pop(voter, None)
        self.add_event(VoterWithdrawnEvent(**new_event_stamp(), decision_id=self._decision_id, voter=voter))
        self._tally_if_everyone_cast()

    def withdraw_person(self, person: PersonId, life_state: LifeState) -> None:
        self.withdraw_people({person: life_state})

    def withdraw_people(self, life_states: Mapping[PersonId, LifeState]) -> None:
        # 死んだ人を全員、選ばれる人から先に外す。投票する人から先に外すと、残りの票がそろってその場で集計され、まだ外していない死んだ人が選ばれる。
        leaving = frozenset(person for person, life_state in life_states.items() if not isinstance(life_state, Alive))
        for person, life_state in life_states.items():
            if isinstance(life_state, Dead):
                self._withdraw_choice(person, leaving)
        for person in life_states:
            if person in leaving:
                self.withdraw_voter(person)

    def withdraw_choice(self, choice: PersonId) -> None:
        self._withdraw_choice(choice, frozenset())

    def _withdraw_choice(self, choice: PersonId, leaving: frozenset[PersonId]) -> None:
        if not self._open or choice not in self._choices:
            return
        self._choices.remove(choice)
        cast_for_choice = frozenset(voter for voter, ballot in self._ballots.items() if ballot == VoteFor(choice))
        for voter in cast_for_choice:
            del self._ballots[voter]
        # 票が戻った人には入れ直せると知らせるので、同時に投票から外れる人は戻った人に数えない
        self.add_event(
            ChoiceWithdrawnEvent(
                **new_event_stamp(),
                decision_id=self._decision_id,
                choice=choice,
                returned_to=cast_for_choice - leaving,
            )
        )

    def close(self) -> None:
        if not self._open:
            return
        self._tally()

    def is_open(self) -> bool:
        return self._open

    def result_awaiting_effect(self) -> VoteResultAwaitingEffect:
        return self._result_awaiting_effect

    def has_result_awaiting_effect(self) -> bool:
        return not isinstance(self._result_awaiting_effect, NoVoteResultAwaitingEffect)

    def note_result_took_effect(self) -> None:
        if not self.has_result_awaiting_effect():
            return
        self._result_awaiting_effect = NoVoteResultAwaitingEffect()
        self.add_event(GroupDecisionResultTookEffectEvent(**new_event_stamp(), decision_id=self._decision_id))

    def involves(self, person: PersonId) -> bool:
        return self._open and (person in self._voters or person in self._choices)

    def ballot_choices_for(self, voter: PersonId, people: tuple[PersonId, ...]) -> tuple[VoteFor | Abstain, ...]:
        if not self._open or voter not in self._voters:
            return ()
        abstain = (Abstain(),) if self._abstain_allowed else ()
        return (*(VoteFor(person) for person in people if person in self._choices), *abstain)

    def ballot_refusal(self, voter: PersonId, choice: VoteFor | Abstain) -> WorldRefusal | None:
        if not self._open:
            return GroupDecisionNotOpenException(f"{self._decision_id} is not open")
        return self._unacceptable(voter, choice)

    def _tally_if_everyone_cast(self) -> None:
        if self._voters <= self._ballots.keys():
            self._tally()

    def _tally(self) -> None:
        self._open = False
        ballots = frozenset(Ballot(voter, choice) for voter, choice in self._ballots.items())
        abstentions = sum(1 for choice in self._ballots.values() if isinstance(choice, Abstain))
        votes = Counter(choice.person for choice in self._ballots.values() if isinstance(choice, VoteFor))
        top = max(votes.values(), default=0)
        leaders = [person for person, count in votes.items() if count == top]
        if len(leaders) == 1 and top > abstentions:
            self._result_awaiting_effect = ChosenByVote(leaders[0])
            self.add_event(
                GroupDecisionReachedEvent(
                    **new_event_stamp(), decision_id=self._decision_id, chosen=leaders[0], ballots=ballots
                )
            )
            return
        self._result_awaiting_effect = NoOneChosenByVote()
        self.add_event(
            GroupDecisionUnresolvedEvent(**new_event_stamp(), decision_id=self._decision_id, ballots=ballots)
        )

    def _accept(self, voter: PersonId, choice: VoteFor | Abstain) -> None:
        refusal = self._unacceptable(voter, choice)
        if refusal is not None:
            raise refusal
        self._ballots[voter] = choice

    def _unacceptable(self, voter: PersonId, choice: VoteFor | Abstain) -> WorldRefusal | None:
        if voter not in self._voters:
            return VoterNotInDecisionException(f"{voter} is not a voter in {self._decision_id}")
        if voter in self._ballots:
            return BallotAlreadyCastException(f"{voter} has already cast in {self._decision_id}")
        if isinstance(choice, Abstain) and not self._abstain_allowed:
            return AbstainNotAllowedException(f"{self._decision_id} does not allow abstaining")
        if isinstance(choice, VoteFor) and choice.person not in self._choices:
            return ChoiceNotInDecisionException(f"{choice.person} is not a choice in {self._decision_id}")
        return None

    def _require_voters(self, voters: frozenset[PersonId]) -> None:
        if not voters:
            raise NoVotersGivenException(f"{self._decision_id} needs at least one voter")
