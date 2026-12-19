from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import UnfillableSceneTextException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
from ai_rpg_world.game_world.domain.perception.salience import Background
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, WorldTick


@final
@dataclass(frozen=True)
class BelongingsTexts:
    received: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        # 品物の名前を書き忘れると、何が増えたかが静かに消えるので、読み込みで断る
        if self.received.placeholders() != {"item"}:
            raise UnfillableSceneTextException(
                f"BelongingsTexts.received must write {{item}} and nothing else, got {self.received.template!r}"
            )

    def received_by(self, person: PersonId, item: DisplayName, at: WorldTick) -> AnnouncementStimulus:
        # 持ち物の出入りは本人にしか分からない。見聞きしたことの言い換えではないので、1 人に 1 つの数に入れない知らせにする
        return AnnouncementStimulus(
            audience=frozenset({person}),
            text=self.received.with_names({"item": item}).about({}),
            salience=Background(),
            kind=StimulusKindInDeliveryOrder.ITEM_RECEIVED,
            at=at,
        )
