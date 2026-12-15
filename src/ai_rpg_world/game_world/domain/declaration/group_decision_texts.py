from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
from ai_rpg_world.game_world.domain.perception.salience import Background, Notable
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.world_progress.group_decision import Abstain, Ballot, VoteFor


@final
@dataclass(frozen=True)
class _Number:
    text: str


@final
@dataclass(frozen=True)
class GroupDecisionTexts:
    ballot_cast: TextWithUnassignedPeople
    choice_withdrawn: TextWithUnassignedPeople
    votes_for: TextWithUnassignedPeople
    abstentions: TextWithUnassignedPeople
    no_ballots: TextWithUnassignedPeople
    ballot: TextWithUnassignedPeople
    abstainers: TextWithUnassignedPeople
    breakdown: TextWithUnassignedPeople
    separator: str
    name_separator: str

    def __post_init__(self) -> None:
        _require("ballot_cast", self.ballot_cast, {"remaining"})
        _require("choice_withdrawn", self.choice_withdrawn, {"choice"})
        _require("votes_for", self.votes_for, {"choice", "count"})
        _require("abstentions", self.abstentions, {"count"})
        _require("no_ballots", self.no_ballots, set())
        _require("ballot", self.ballot, {"voter", "choice"})
        _require("abstainers", self.abstainers, {"voters"})
        _require("breakdown", self.breakdown, {"ballots"})

    def ballot_cast_to(
        self, voter: PersonId, voters: frozenset[PersonId], yet_to_cast: frozenset[PersonId], at: WorldTick
    ) -> tuple[AnnouncementStimulus, ...]:
        # 最後の 1 票のあとはすぐ結果が届くので、残りが無いことは知らせない
        if not yet_to_cast:
            return ()
        text = self.ballot_cast.with_names({"remaining": _Number(str(len(yet_to_cast)))}).about({})
        return (
            AnnouncementStimulus(
                audience=voters - {voter},
                text=text,
                salience=Background(),
                kind=StimulusKindInDeliveryOrder.BALLOT_CAST,
                at=at,
            ),
        )

    def choice_withdrawn_to(
        self, choice: PersonId, returned_to: frozenset[PersonId], at: WorldTick
    ) -> tuple[AnnouncementStimulus, ...]:
        # 票の中身を明かさない投票でも漏れないよう、自分の票が戻ったことは戻された人にだけ知らせる
        if not returned_to:
            return ()
        text = self.choice_withdrawn.about({"choice": choice})
        return (
            AnnouncementStimulus(
                audience=returned_to,
                text=text,
                salience=Notable(),
                kind=StimulusKindInDeliveryOrder.BALLOT_RETURNED,
                at=at,
            ),
        )

    def result_announced(
        self,
        announcement: TextWithUnassignedPeople,
        people: dict[str, PersonId],
        ballots: frozenset[Ballot],
        reveals_ballots: bool,
        audience: frozenset[PersonId],
        at: WorldTick,
    ) -> AnnouncementStimulus:
        tally = self.tally_of(ballots)
        text = announcement.with_text("tally", tally.template)
        written = text.placeholders()
        result = text.about({key: person for key, person in {**people, **tally.people}.items() if key in written})
        breakdown = self.breakdown_of(ballots) if reveals_ballots else None
        if breakdown is not None:
            result = result.followed_by(breakdown)
        return AnnouncementStimulus(
            audience=audience,
            text=result,
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.GROUP_DECISION_ENDED,
            at=at,
        )

    def tally_of(self, ballots: frozenset[Ballot]) -> TextAboutPeople:
        votes = _votes(ballots)
        abstentions = sum(1 for ballot in ballots if isinstance(ballot.choice, Abstain))
        if not votes and not abstentions:
            return self.no_ballots.about({})
        parts = [
            _naming(self.votes_for.with_names({"count": _Number(str(count))}), {"choice": (f"tally_{i}", choice)})
            for i, (choice, count) in enumerate(votes, start=1)
        ]
        if abstentions:
            parts.append(self.abstentions.with_names({"count": _Number(str(abstentions))}).about({}))
        return _joined(parts, self.separator)

    def breakdown_of(self, ballots: frozenset[Ballot]) -> TextAboutPeople | None:
        if not ballots:
            return None
        order = {choice: rank for rank, (choice, _) in enumerate(_votes(ballots))}
        cast_for = sorted(
            ((ballot.voter, ballot.choice.person) for ballot in ballots if isinstance(ballot.choice, VoteFor)),
            key=lambda cast: (order[cast[1]], cast[0].value),
        )
        parts = [
            _naming(self.ballot, {"voter": (f"ballot_voter_{i}", voter), "choice": (f"ballot_choice_{i}", choice)})
            for i, (voter, choice) in enumerate(cast_for, start=1)
        ]
        abstained = sorted(
            (ballot.voter for ballot in ballots if isinstance(ballot.choice, Abstain)), key=lambda voter: voter.value
        )
        if abstained:
            names = _joined(
                [
                    _naming(TextWithUnassignedPeople("{voter}"), {"voter": (f"abstainer_{i}", voter)})
                    for i, voter in enumerate(abstained, start=1)
                ],
                self.name_separator,
            )
            parts.append(_spliced(self.abstainers, "voters", names))
        return _spliced(self.breakdown, "ballots", _joined(parts, self.separator))


def _votes(ballots: Iterable[Ballot]) -> list[tuple[PersonId, int]]:
    counts = Counter(ballot.choice.person for ballot in ballots if isinstance(ballot.choice, VoteFor))
    return sorted(counts.items(), key=lambda item: (-item[1], item[0].value))


def _naming(text: TextWithUnassignedPeople, people: dict[str, tuple[str, PersonId]]) -> TextAboutPeople:
    renamed = text
    for placeholder, (key, _) in people.items():
        renamed = renamed.with_text(placeholder, TextWithUnassignedPeople(f"{{{key}}}"))
    return renamed.about({key: person for key, person in people.values()})


def _joined(parts: list[TextAboutPeople], separator: str) -> TextAboutPeople:
    joined = parts[0]
    for part in parts[1:]:
        joined = joined.followed_by(TextWithUnassignedPeople.literal(separator).about({})).followed_by(part)
    return joined


def _spliced(text: TextWithUnassignedPeople, placeholder: str, inner: TextAboutPeople) -> TextAboutPeople:
    return text.with_text(placeholder, inner.template).about(dict(inner.people))


def _require(field: str, text: TextWithUnassignedPeople, placeholders: set[str]) -> None:
    # 書き忘れた名前や数は静かに消え、知らない名前は知らせのたびに文を作れなくなるので、読み込みで断る
    if text.placeholders() != placeholders:
        raise GroupDecisionTextPlaceholderException(
            f"group_decision_texts.{field} must write {sorted(placeholders)}, got {text.template!r}"
        )
