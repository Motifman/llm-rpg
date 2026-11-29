from __future__ import annotations

from typing import final

from ai_rpg_world.being.contract_json.observation_json import observation_from_json, observation_to_json
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.persistence.json_parts import (
    distinct_items,
    enum_from_json,
    enum_to_json,
    exact_fields,
    json_int,
    json_str,
    keyed_items,
    optional_from_json,
    ordered_items,
)
from ai_rpg_world.play_session.domain.addressed_people import AddressedPeople
from ai_rpg_world.play_session.domain.choice_failure_streak import ChoiceFailureStreak
from ai_rpg_world.play_session.domain.failures_by_person import FailuresByPerson
from ai_rpg_world.play_session.domain.observations_held_while_choosing import ObservationsHeldWhileChoosing
from ai_rpg_world.play_session.domain.open_round import OpenRound
from ai_rpg_world.play_session.domain.turn_rounds import RoundCount, RoundsStoppedAs, TurnRoundsMemento
from ai_rpg_world.play_session.domain.turn_skip import TurnSkipReason
from ai_rpg_world.play_session.domain.waiting_people import WaitingPeople, WaitingSince


def _person_from_json(raw: object) -> PersonId:
    return PersonId(json_str(raw))


def _people_to_json(people: frozenset[PersonId]) -> object:
    return sorted(person.value for person in people)


def _open_round_to_json(opened: OpenRound | None) -> object:
    if opened is None:
        return None
    return {
        "number": opened.number,
        "due": [p.value for p in opened.due],
        "finished": [p.value for p in opened.finished],
    }


def _open_round_from_json(raw: object) -> OpenRound:
    fields = exact_fields(raw, ("number", "due", "finished"))
    return OpenRound(
        json_int(fields["number"]),
        ordered_items(fields["due"], _person_from_json),
        ordered_items(fields["finished"], _person_from_json),
    )


def _held_to_json(held: ObservationsHeldWhileChoosing) -> object:
    return {
        "choosing": _people_to_json(held.choosing),
        "held": {p.value: [observation_to_json(o) for o in observations] for p, observations in held.held.items()},
    }


def _held_from_json(raw: object) -> ObservationsHeldWhileChoosing:
    fields = exact_fields(raw, ("choosing", "held"))
    return ObservationsHeldWhileChoosing(
        distinct_items(fields["choosing"], _person_from_json),
        keyed_items(fields["held"], PersonId, lambda observations: ordered_items(observations, observation_from_json)),
    )


def _waiting_since_from_json(raw: object) -> WaitingSince:
    fields = exact_fields(raw, ("since_round", "reason"))
    return WaitingSince(json_int(fields["since_round"]), enum_from_json(fields["reason"], TurnSkipReason))


def _streak_to_json(streak: ChoiceFailureStreak) -> object:
    return {
        "reasons": list(streak.reasons),
        "rounds": sorted(streak.rounds),
        "given_up_on": list(streak.given_up_on),
    }


def _streak_from_json(raw: object) -> ChoiceFailureStreak:
    fields = exact_fields(raw, ("reasons", "rounds", "given_up_on"))
    return ChoiceFailureStreak(
        ordered_items(fields["reasons"], json_str),
        distinct_items(fields["rounds"], json_int),
        ordered_items(fields["given_up_on"], json_str),
    )


@final
class TurnRoundsCodec:
    kind = "turn_rounds"
    version = 2
    memento_type = TurnRoundsMemento

    def to_json(self, memento: TurnRoundsMemento) -> object:
        return {
            "world": memento.world.value,
            "round_limit": memento.round_limit.value,
            "wake_waiting_after": memento.wake_waiting_after.value,
            "closed_rounds": memento.closed_rounds,
            "open_round": _open_round_to_json(memento.open_round),
            "held": _held_to_json(memento.held),
            "waiting": {
                p.value: {"since_round": w.since_round, "reason": enum_to_json(w.reason)}
                for p, w in memento.waiting.by_person.items()
            },
            "addressed": _people_to_json(memento.addressed.people),
            "failures_by_person": {p.value: count for p, count in memento.failures_by_person.counts.items()},
            "failure_streak": _streak_to_json(memento.failure_streak),
            "stopped_as": None if memento.stopped_as is None else enum_to_json(memento.stopped_as),
        }

    def from_json(self, raw: object) -> TurnRoundsMemento:
        fields = exact_fields(
            raw,
            (
                "world",
                "round_limit",
                "wake_waiting_after",
                "closed_rounds",
                "open_round",
                "held",
                "waiting",
                "addressed",
                "failures_by_person",
                "failure_streak",
                "stopped_as",
            ),
        )
        return TurnRoundsMemento(
            world=WorldId(json_str(fields["world"])),
            round_limit=RoundCount(json_int(fields["round_limit"])),
            wake_waiting_after=RoundCount(json_int(fields["wake_waiting_after"])),
            closed_rounds=json_int(fields["closed_rounds"]),
            open_round=optional_from_json(fields["open_round"], _open_round_from_json),
            held=_held_from_json(fields["held"]),
            waiting=WaitingPeople(keyed_items(fields["waiting"], PersonId, _waiting_since_from_json)),
            addressed=AddressedPeople(distinct_items(fields["addressed"], _person_from_json)),
            failures_by_person=FailuresByPerson(keyed_items(fields["failures_by_person"], PersonId, json_int)),
            failure_streak=_streak_from_json(fields["failure_streak"]),
            stopped_as=optional_from_json(fields["stopped_as"], lambda raw: enum_from_json(raw, RoundsStoppedAs)),
        )
