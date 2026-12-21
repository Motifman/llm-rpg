from __future__ import annotations

from dataclasses import dataclass
from string import Formatter
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.declaration.time_and_weather import NoDayNight
from ai_rpg_world.game_world.domain.declaration.time_and_weather.day_and_clock_time import DayAndClockTime
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey
from ai_rpg_world.game_world.domain.people import (
    PeopleSeenBy,
    PersonAssignedInText,
    PersonRef,
    TextAboutPeople,
    TextWithAssignedPeople,
    TextWithUnassignedPeople,
    ViewerInText,
)
from ai_rpg_world.game_world.domain.person import Busy
from ai_rpg_world.game_world.domain.person.shown_body import BodyChange
from ai_rpg_world.game_world.domain.rules.hunger_rule import HungerRule, NoHunger
from ai_rpg_world.game_world.domain.value_object import (
    DescriptionText,
    DisplayName,
    FatigueAmount,
    HitPoints,
    HungerAmount,
    ItemSpecId,
    PersonId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.world_progress.group_decision import Abstain, VoteFor

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.surroundings_texts import SceneTexts
    from ai_rpg_world.game_world.domain.declaration.time_and_weather.clock_wording import ClockWording
    from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTexts
    from ai_rpg_world.game_world.domain.whereabouts.location import TravelInProgress


@final
@dataclass(frozen=True)
class CarriedKind:
    spec: ItemSpecId
    name: DisplayName
    description: DescriptionText
    count: int
    held: bool
    left: DisplayName | None

    def notes(self, wording: SceneTexts) -> str:
        notes = [*([wording.belonging_held] if self.held else []), *([] if self.left is None else [self.left.text])]
        if not notes:
            return ""
        return wording.belonging_notes.format(notes=wording.belonging_notes_joiner.join(notes))


@final
@dataclass(frozen=True)
class FeltStatusEffect:
    name: DisplayName
    feels: str


@final
@dataclass(frozen=True)
class DoingNow:
    """``until`` が None なのは、昼夜の無い世界で時刻を書けないとき。"""

    text: TextWithAssignedPeople
    until: DayAndClockTime | None


@final
@dataclass(frozen=True)
class NotDoingAnything:
    pass


@final
@dataclass(frozen=True)
class OwnBallot:
    decision: DisplayName
    choice: PersonRef | ViewerInText | Abstain

    def line(self, wording: SceneTexts, holes: dict[str, PersonAssignedInText]) -> str:
        if isinstance(self.choice, Abstain):
            return _escaped(wording.own_abstention.format(decision=self.decision.text))
        text = TextWithUnassignedPeople(wording.own_vote).with_names({"decision": self.decision})
        return _rekeyed(text.assign({"choice": self.choice}), f"ballot_{len(holes) + 1}_", holes)


@final
@dataclass(frozen=True)
class Oneself:
    belongings: tuple[CarriedKind, ...]
    hp: HitPoints
    hunger: HungerAmount
    hunger_rule: HungerRule | NoHunger
    fatigue: FatigueAmount
    fatigue_limit: FatigueAmount
    fatigue_felt: DisplayName | None
    change: BodyChange
    status_effects: tuple[FeltStatusEffect, ...]
    doing: DoingNow | NotDoingAnything
    ballots: tuple[OwnBallot, ...]

    @classmethod
    def of(cls, person: PersonId, facts: WorldFacts, action_texts: ActionTexts) -> Oneself:
        inventory = facts.inventory(person)
        vitals = facts.vitals(person)
        rules = facts.rules()
        held = set(inventory.held_items())
        # 同じ種類でも手に持っている物と荷の中の物は別の行にする。手に持っているかで、そのまま使えるかが変わるため。
        # 残りの見え方が違う物も別の行にする。灯した時刻が違えば尽きる時刻も違うため
        counts: dict[tuple[ItemSpecId, bool, DisplayName | None], int] = {}
        now = facts.now()
        for item in inventory.items():
            carried = facts.item(item)
            key = (carried.spec_id, item in held, carried.left_to_last(now))
            counts[key] = counts.get(key, 0) + 1
        specs = {spec: facts.nouns().item_spec_of(spec) for spec, _, _ in counts}
        return cls(
            belongings=tuple(
                CarriedKind(
                    spec=spec,
                    name=specs[spec].name,
                    description=specs[spec].description,
                    count=count,
                    held=is_held,
                    left=left,
                )
                for (spec, is_held, left), count in counts.items()
            ),
            hp=vitals.hp(),
            hunger=vitals.hunger(),
            hunger_rule=rules.hunger,
            fatigue=vitals.fatigue(),
            fatigue_limit=rules.fatigue.limit,
            fatigue_felt=rules.fatigue.level_of(vitals.fatigue()).felt_as,
            change=vitals.change_since_shown(),
            status_effects=tuple(
                FeltStatusEffect(effect.declaration.name, effect.declaration.felt_as())
                for effect in vitals.felt_status_effects()
            ),
            doing=_doing_now(person, facts, action_texts),
            ballots=_own_ballots(person, facts),
        )

    def lines(self, wording: SceneTexts) -> list[str]:
        return [*self._belonging_lines(wording), *self._body_lines(wording)]

    def _belonging_lines(self, wording: SceneTexts) -> list[str]:
        if not self.belongings:
            return []
        return [
            wording.belongings,
            *(
                wording.belonging.format(
                    item=kind.name.text,
                    count=wording.belonging_count.format(count=kind.count) if kind.count > 1 else "",
                    description=wording.belonging_description.format(description=kind.description.text),
                    notes=kind.notes(wording),
                )
                for kind in self.belongings
            ),
        ]

    def _body_lines(self, wording: SceneTexts) -> list[str]:
        return [
            wording.body,
            wording.hit_points.format(
                tier=wording.hit_points_tiers.name_of(self.hp).text,
                current=self.hp.current,
                maximum=self.hp.maximum,
                change=_change(self.change.hp, wording),
            ),
            *self.hunger_rule.lines_of(self.hunger, _change(self.change.hunger, wording), wording),
            wording.fatigue.format(
                tier=wording.need_tiers.name_of(self.fatigue.value, self.fatigue_limit.value).text,
                amount=self.fatigue.value,
                limit=self.fatigue_limit.value,
                change=_change(self.change.fatigue, wording),
            ),
            *([] if self.fatigue_felt is None else [wording.fatigue_felt.format(feel=self.fatigue_felt.text)]),
            *(
                wording.status_effect.format(name=effect.name.text, feels=effect.feels)
                for effect in self.status_effects
            ),
        ]

    def ballot_lines(self, wording: SceneTexts, holes: dict[str, PersonAssignedInText]) -> list[str]:
        if not self.ballots:
            return []
        return [_escaped(wording.own_ballots), *(ballot.line(wording, holes) for ballot in self.ballots)]

    def doing_lines(
        self, wording: SceneTexts, clock: ClockWording, holes: dict[str, PersonAssignedInText]
    ) -> list[str]:
        """人の穴の名前を場面のほかの人と重ならないものに変え、``holes`` に足した行を、format の書き方で返す。"""
        if isinstance(self.doing, NotDoingAnything):
            return []
        filled = {
            "doing": _rekeyed(self.doing.text, "doing_", holes),
            "until": _escaped(
                "" if self.doing.until is None else wording.doing_until.format(time=clock.display(self.doing.until))
            ),
        }
        return [
            "".join(
                _escaped(literal) + ("" if name is None else filled[name])
                for literal, name, _, _ in Formatter().parse(wording.doing)
            )
        ]


def _own_ballots(person: PersonId, facts: WorldFacts) -> tuple[OwnBallot, ...]:
    people = PeopleSeenBy.in_world(person, facts)
    cast = (
        (decision.name, facts.group_decision(decision).ballot_of(person))
        for decision in facts.nouns().all_group_decisions()
    )
    return tuple(
        OwnBallot(name, people.in_text(choice.person) if isinstance(choice, VoteFor) else choice)
        for name, choice in cast
        if choice is not None
    )


def _doing_now(person: PersonId, facts: WorldFacts, action_texts: ActionTexts) -> DoingNow | NotDoingAnything:
    vitals = facts.vitals(person)
    now = facts.now()
    travel = facts.whereabouts().travel_of(vitals.occupant_in_world(facts.rules().departed_persons_act))
    if travel is not None:
        return _doing(person, facts, _travelling(person, travel, facts, action_texts), travel.arrives_at(now))
    busy = vitals.doing_at(now)
    if not isinstance(busy, Busy):
        return NotDoingAnything()
    return _doing(person, facts, busy.doing, busy.until)


def _travelling(
    person: PersonId, travel: TravelInProgress, facts: WorldFacts, action_texts: ActionTexts
) -> TextAboutPeople:
    nouns = facts.nouns()
    return action_texts.ongoing_of(ActionTextKey.TRAVEL).about_named(
        {"actor": person},
        {"origin": nouns.spot_of(travel.route.start).name, "destination": nouns.spot_of(travel.route.destination).name},
    )


def _doing(person: PersonId, facts: WorldFacts, text: TextAboutPeople, until: WorldTick) -> DoingNow:
    day_night = facts.day_night()
    shown_until = None if isinstance(day_night, NoDayNight) else day_night.day_and_clock_time_at(until)
    return DoingNow(text=text.seen_by(PeopleSeenBy.in_world(person, facts)), until=shown_until)


def _rekeyed(text: TextWithAssignedPeople, prefix: str, holes: dict[str, PersonAssignedInText]) -> str:
    rebuilt: list[str] = []
    for literal, name, _, _ in Formatter().parse(text.template):
        rebuilt.append(_escaped(literal))
        if name is not None:
            holes[f"{prefix}{name}"] = text.people[name]
            rebuilt.append(f"{{{prefix}{name}}}")
    return "".join(rebuilt)


def _escaped(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


def _change(amount: int, wording: SceneTexts) -> str:
    if amount == 0:
        return ""
    return wording.body_change.format(change=f"{amount:+d}")
