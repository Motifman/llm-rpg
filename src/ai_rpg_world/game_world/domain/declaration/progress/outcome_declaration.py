from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.world_progress_exception import (
    UnknownPersonInOutcomeAnnouncementException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import OutcomeId, PersonId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus

_EACH_PERSON = "each_person"


@final
@dataclass(frozen=True)
class OutcomeDeclaration:
    outcome_id: OutcomeId
    announcement: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        unknown = sorted(self.announcement.placeholders() - {_EACH_PERSON})
        if unknown:
            raise UnknownPersonInOutcomeAnnouncementException(
                f"an outcome announcement can name only {{{_EACH_PERSON}}}, the person who reached it,"
                f" but {self.announcement.template!r} names {unknown}; write {{{_EACH_PERSON}}} or remove the braces"
            )

    def announcement_to(self, person: PersonId, at: WorldTick) -> AnnouncementStimulus:
        # perception をモジュールの頭で import すると、action の読み込みと循環する。
        from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
        from ai_rpg_world.game_world.domain.perception.salience import Notable
        from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import (
            StimulusKindInDeliveryOrder,
        )

        return AnnouncementStimulus(
            audience=frozenset({person}),
            text=self.announcement.about(
                {_EACH_PERSON: person} if _EACH_PERSON in self.announcement.placeholders() else {}
            ),
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.OUTCOME_DECIDED,
            at=at,
            reaches_who_left_the_world=True,
        )
