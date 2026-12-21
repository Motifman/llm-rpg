from __future__ import annotations

from dataclasses import dataclass
from string import Formatter
from typing import final

from ai_rpg_world.game_world.domain.declaration.body_tiers import HitPointsTiers, NeedTiers
from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import (
    BlankPeopleJoinerException,
    NoPeopleToListException,
    PeopleNotWrittenOnceException,
    PersonInSurroundingsNoticeException,
    UnfillableSceneTextException,
)
from ai_rpg_world.game_world.domain.people import (
    PersonAssignedInText,
    PersonRef,
    TextWithUnassignedPeople,
    Unidentified,
)
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName

_PEOPLE = "people"


SCENE_LINE_NAMES = {
    "description": ("description",),
    "atmosphere": ("parts",),
    "lighting": ("lighting",),
    "sound": ("sound",),
    "temperature": ("temperature",),
    "smell": ("smell",),
    "atmosphere_joiner": (),
    "weather": ("weather",),
    "clock": ("time",),
    "day_phase": ("phase",),
    "dark_day_phase": ("phase",),
    "destinations": (),
    "destination": ("passage", "spot", "status"),
    "destination_description": ("description",),
    "passable": (),
    "impassable": ("state",),
    "distant_views": (),
    "distant_view": ("view",),
    "seen_beyond": ("spot", "people"),
    "seen_beyond_with_fallen": ("spot", "people", "fallen"),
    "fallen_seen_beyond": ("spot", "fallen"),
    "names_joiner_for_two": (),
    "names_joiner": (),
    "shapes_beyond": ("spot", "count"),
    "shapes_beyond_with_fallen": ("spot", "count", "fallen"),
    "fallen_shapes_beyond": ("spot", "fallen"),
    "objects": (),
    "object": ("object", "look", "description"),
    "object_without_look": ("object", "description"),
    "no_objects": (),
    "no_objects_in_dark": (),
    "objects_in_dark": (),
    "monsters": (),
    "monster": ("monster", "health", "doing", "description"),
    "monster_dead": ("monster", "description"),
    "monster_in_the_dark": (),
    "people": (),
    "no_people": (),
    "person": ("person", "condition", "carried"),
    "person_looks": ("looks",),
    "person_down": (),
    "person_dead": (),
    "carried": ("items",),
    "carrying_nothing": (),
    "carried_joiner": (),
    "belongings": (),
    "belonging": ("item", "count", "description", "notes"),
    "belonging_count": ("count",),
    "belonging_description": ("description",),
    "belonging_notes": ("notes",),
    "belonging_notes_joiner": (),
    "belonging_held": (),
    "body": (),
    "hit_points": ("tier", "current", "maximum", "change"),
    "hunger": ("tier", "amount", "limit", "change"),
    "fatigue": ("tier", "amount", "limit", "change"),
    "body_change": ("change",),
    "fatigue_felt": ("feel",),
    "status_effect": ("name", "feels"),
    "doing": ("doing", "until"),
    "doing_until": ("time",),
    "own_ballots": (),
    "own_vote": ("decision", "choice"),
    "own_abstention": ("decision",),
}


@final
@dataclass(frozen=True)
class SceneTexts:
    heading: DisplayName
    description: str
    atmosphere: str
    lighting: str
    sound: str
    temperature: str
    smell: str
    atmosphere_joiner: str
    weather: str
    clock: str
    day_phase: str
    dark_day_phase: str
    destinations: str
    destination: str
    destination_description: str
    passable: str
    impassable: str
    distant_views: str
    distant_view: str
    seen_beyond: str
    seen_beyond_with_fallen: str
    fallen_seen_beyond: str
    names_joiner_for_two: str
    names_joiner: str
    shapes_beyond: str
    shapes_beyond_with_fallen: str
    fallen_shapes_beyond: str
    objects: str
    object: str
    object_without_look: str
    no_objects: str
    no_objects_in_dark: str
    objects_in_dark: str
    monsters: str
    monster: str
    monster_dead: str
    monster_in_the_dark: str
    people: str
    no_people: str
    person: str
    person_looks: str
    person_down: str
    person_dead: str
    carried: str
    carrying_nothing: str
    carried_joiner: str
    belongings: str
    belonging: str
    belonging_count: str
    belonging_description: str
    belonging_notes: str
    belonging_notes_joiner: str
    belonging_held: str
    body: str
    hit_points: str
    hunger: str
    fatigue: str
    fatigue_felt: str
    status_effect: str
    doing: str
    doing_until: str
    own_ballots: str
    own_vote: str
    own_abstention: str
    body_change: str
    need_tiers: NeedTiers
    hit_points_tiers: HitPointsTiers
    ground_items: DisplayName
    count_mark: DisplayName
    pitch_dark: DisplayName

    def __post_init__(self) -> None:
        # 書けない言い回しと、埋めるべき値を書き忘れた言い回しを、場面を書くときではなく、読み込みのときに断る
        for field_name, names in SCENE_LINE_NAMES.items():
            text = getattr(self, field_name)
            try:
                written = {name for _, name, _, _ in Formatter().parse(text) if name is not None}
                if written != set(names):
                    raise UnfillableSceneTextException(
                        f"SceneTexts.{field_name} must write exactly {sorted(names)}, got {text!r}"
                    )
                text.format(**dict.fromkeys(names, ""))
            except ValueError as error:
                raise UnfillableSceneTextException(f"SceneTexts.{field_name} cannot be read: {text!r}") from error


@final
@dataclass(frozen=True)
class SurroundingsTexts:
    people_here: TextWithUnassignedPeople
    down_here: TextWithUnassignedPeople
    dead_here: TextWithUnassignedPeople
    joiner: str
    waking: TextWithUnassignedPeople
    scene: SceneTexts

    def __post_init__(self) -> None:
        for name, text in (
            ("people_here", self.people_here),
            ("down_here", self.down_here),
            ("dead_here", self.dead_here),
        ):
            if _holes_in(text) != [_PEOPLE]:
                raise PeopleNotWrittenOnceException(
                    f"SurroundingsTexts.{name} must write {{{_PEOPLE}}} exactly once and nothing else,"
                    f" got {text.template!r}"
                )
        if self.waking.placeholders():
            raise PersonInSurroundingsNoticeException(
                f"SurroundingsTexts.waking cannot name people, got {self.waking.template!r}"
            )
        if not isinstance(self.joiner, str) or not self.joiner.strip() or self.joiner.splitlines() != [self.joiner]:
            raise BlankPeopleJoinerException(
                f"SurroundingsTexts.joiner must be a non-blank single line, got {self.joiner!r}"
            )

    def scene_as_seen(
        self,
        *,
        people: tuple[PersonRef | Unidentified, ...],
        down: tuple[PersonRef | Unidentified, ...],
        dead: tuple[PersonRef | Unidentified, ...],
    ) -> TextWithAssignedPeople:
        if not people and not down and not dead:
            raise NoPeopleToListException("there is no one to list in the surroundings")
        holes: dict[str, PersonAssignedInText] = {}
        parts = [
            self._listing(text, group, holes)
            for text, group in ((self.people_here, people), (self.down_here, down), (self.dead_here, dead))
            if group
        ]
        return TextWithUnassignedPeople("".join(parts)).assign(holes)

    def _listing(
        self,
        text: TextWithUnassignedPeople,
        group: tuple[PersonRef | Unidentified, ...],
        holes: dict[str, PersonAssignedInText],
    ) -> str:
        # 1 つの穴には 1 人しか入らず、名前は見る人の側で埋まる。つなぐのは名前ではなく穴どうしになる。
        keys = []
        for person in group:
            key = f"person_{len(holes) + 1}"
            holes[key] = person
            keys.append(key)
        listed = TextWithUnassignedPeople.literal(self.joiner).template.join(f"{{{key}}}" for key in keys)
        rebuilt: list[str] = []
        for literal, field_name, _, _ in Formatter().parse(text.template):
            rebuilt.append(TextWithUnassignedPeople.literal(literal).template)
            if field_name is not None:
                rebuilt.append(listed)
        return "".join(rebuilt)


def _holes_in(text: TextWithUnassignedPeople) -> list[str]:
    return [field_name for _, field_name, _, _ in Formatter().parse(text.template) if field_name is not None]
