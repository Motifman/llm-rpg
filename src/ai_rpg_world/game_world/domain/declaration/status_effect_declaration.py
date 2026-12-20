from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.status_effect_exception import (
    BlankStatusEffectTextException,
    PersonNamedInStatusEffectTextException,
    StatusEffectTicksBelowTwoException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    PersonId,
    StatusEffectType,
    Ticks,
    WorldTick,
)

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.perception.bodily_stimulus import BodilyStimulus


def require_status_effect_ticks(ticks: Ticks) -> None:
    # 1 だと、毎 tick 付け直す場所で、終わった知らせとかかった知らせが毎 tick 並ぶ
    if ticks < Ticks(2):
        raise StatusEffectTicksBelowTwoException(
            f"a status effect lasts at least 2 ticks, got {ticks.value}; write damage for a single blow"
        )


@final
@dataclass(frozen=True)
class StatusEffectDeclaration:
    status_effect_type: StatusEffectType
    name: DisplayName
    damage_per_tick: Damage
    feels: TextWithUnassignedPeople
    began_text: TextWithUnassignedPeople
    ended_text: TextWithUnassignedPeople
    seen_as: DisplayName | None

    def __post_init__(self) -> None:
        for field_name, text in (
            ("feels", self.feels),
            ("began_text", self.began_text),
            ("ended_text", self.ended_text),
            ("seen_as", None if self.seen_as is None else TextWithUnassignedPeople(self.seen_as.text)),
        ):
            if text is None:
                continue
            if not text.template.strip():
                raise BlankStatusEffectTextException(f"{field_name} must say something, got {text.template!r}")
            if text.placeholders():
                raise PersonNamedInStatusEffectTextException(
                    f"{field_name} speaks of the one person who has the status effect and cannot name people,"
                    f" got {text.template!r}; remove the braces"
                )

    def felt_as(self) -> str:
        return self.feels.template.format()

    def looks(self) -> tuple[DisplayName, ...]:
        return () if self.seen_as is None else (self.seen_as,)

    def began_in(self, person: PersonId, at: WorldTick) -> BodilyStimulus:
        # perception をモジュールの頭で import すると、action の読み込みと循環する。
        from ai_rpg_world.game_world.domain.perception.bodily_stimulus import BodilyStimulus
        from ai_rpg_world.game_world.domain.perception.salience import Notable
        from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import (
            StimulusKindInDeliveryOrder,
        )

        return BodilyStimulus(
            person=person,
            text=self.began_text.about({}),
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.STATUS_EFFECT_BEGAN,
            at=at,
        )

    def ended_in(self, person: PersonId, at: WorldTick) -> BodilyStimulus:
        from ai_rpg_world.game_world.domain.perception.bodily_stimulus import BodilyStimulus
        from ai_rpg_world.game_world.domain.perception.salience import Background
        from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import (
            StimulusKindInDeliveryOrder,
        )

        return BodilyStimulus(
            person=person,
            text=self.ended_text.about({}),
            salience=Background(),
            kind=StimulusKindInDeliveryOrder.STATUS_EFFECT_ENDED,
            at=at,
        )
