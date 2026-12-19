from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.time_and_weather.day_phase_name import DayPhaseName
from ai_rpg_world.game_world.domain.declaration.time_and_weather.everyone_awake import EveryoneAwake
from ai_rpg_world.game_world.domain.declaration.time_and_weather.time_of_day import TimeOfDay
from ai_rpg_world.game_world.domain.exception.time_and_weather_exception import (
    PersonInDayPhaseAnnouncementException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.perception.stimulus import Stimulus


@final
@dataclass(frozen=True)
class DayPhaseDeclaration:
    name: DayPhaseName
    display_name: DisplayName
    begins_at: TimeOfDay
    dark: bool
    announcement: TextWithUnassignedPeople | NoAnnouncement
    audience: PeopleSelection | EveryoneAwake

    def __post_init__(self) -> None:
        # 時間帯は誰かが起こすものではなく、知らせの文に当てる人がいない。
        if isinstance(self.announcement, TextWithUnassignedPeople) and self.announcement.placeholders():
            raise PersonInDayPhaseAnnouncementException(
                f"a day phase announcement cannot name people, but {self.announcement.template!r}"
                f" names {sorted(self.announcement.placeholders())}; remove the braces"
            )

    def addressees(self, facts: WorldFacts, at: WorldTick) -> frozenset[PersonId]:
        # action と perception をモジュールの頭で import すると循環する。
        from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing

        chosen = self.audience.select(facts, WorldTimePassing(at))
        # 倒れている人にためると、目覚めたときに古い時間帯が届いて今の時刻と食い違う (D2203)。
        return frozenset(
            person
            for person in chosen
            if not facts.vitals(person).is_down() and not facts.outcomes().has_left_the_world(person)
        )

    def stimuli_when_entered(self, facts: WorldFacts, at: WorldTick) -> tuple[Stimulus, ...]:
        from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
        from ai_rpg_world.game_world.domain.perception.salience import Background
        from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import (
            StimulusKindInDeliveryOrder,
        )

        if isinstance(self.announcement, NoAnnouncement):
            return ()
        return (
            AnnouncementStimulus(
                audience=self.addressees(facts, at),
                text=self.announcement.about({}),
                salience=Background(),
                kind=StimulusKindInDeliveryOrder.TIME_OF_DAY_CHANGED,
                at=at,
                kept_while_fainted=False,
            ),
        )
