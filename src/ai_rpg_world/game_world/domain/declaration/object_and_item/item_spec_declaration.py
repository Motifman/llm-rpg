from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import final

from ai_rpg_world.game_world.domain.declaration.object_and_item._state_keys import require_own_distinct_keys
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_kind import (
    ChoiceStateKind,
    CountStateKind,
    FlagStateKind,
    ItemStateKind,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_value import StateValue
from ai_rpg_world.game_world.domain.exception.object_and_item_declaration_exception import (
    ItemStateKindNotAllowedException,
    LastingTicksBelowOneException,
    LeftToLastTiersException,
    LightKeyNotDeclaredException,
    StateValueMismatchesKindException,
)
from ai_rpg_world.game_world.domain.exception.objects_and_items_exception import (
    ItemDoesNotRunOutException,
    ItemHasNotRunOutException,
)
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.text_with_unassigned_people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import (
    DescriptionText,
    DisplayName,
    HandsNeeded,
    ItemSpecId,
    Rate,
    StateKeyId,
    Ticks,
)


@final
@dataclass(frozen=True)
class ItemStateKeyDeclaration:
    item_spec_id: ItemSpecId
    key: StateKeyId
    kind: ItemStateKind
    initial: StateValue

    def __post_init__(self) -> None:
        if not isinstance(self.kind, (FlagStateKind, CountStateKind, ChoiceStateKind)):
            raise ItemStateKindNotAllowedException(
                f"{self.item_spec_id.value}.{self.key.value} cannot be {self.kind!r} on an item"
            )
        if not self.kind.accepts(self.initial):
            raise StateValueMismatchesKindException(
                f"initial {self.initial!r} of {self.item_spec_id.value}.{self.key.value} does not fit {self.kind!r}"
            )

    def require_fits(self, value: StateValue) -> None:
        if not self.kind.accepts(value):
            raise StateValueMismatchesKindException(
                f"{value!r} does not fit {self.kind!r} of {self.item_spec_id.value}.{self.key.value}"
            )


@final
@dataclass(frozen=True)
class LitWhen:
    key: StateKeyId
    value: StateValue


@final
@dataclass(frozen=True)
class NotALightSource:
    pass


@final
@dataclass(frozen=True)
class LeftToLastTier:
    at_least: Rate
    text: DisplayName


@final
@dataclass(frozen=True)
class LeftToLastTexts:
    tiers: tuple[LeftToLastTier, ...]

    def __post_init__(self) -> None:
        bounds = [tier.at_least.value for tier in self.tiers]
        if not bounds or bounds[-1] != 0.0:
            raise LeftToLastTiersException(f"LeftToLastTexts must end at 0, got {bounds}")
        if any(higher <= lower for higher, lower in pairwise(bounds)):
            raise LeftToLastTiersException(f"LeftToLastTexts must fall strictly, got {bounds}")

    def text_of(self, left: Ticks, whole: Ticks) -> DisplayName:
        return next(tier.text for tier in self.tiers if left.value >= tier.at_least.value * whole.value)


@final
@dataclass(frozen=True)
class Lasts:
    ticks: Ticks
    ended_text: DescriptionText
    left_texts: LeftToLastTexts

    def __post_init__(self) -> None:
        if self.ticks < Ticks(1):
            raise LastingTicksBelowOneException(f"Lasts ticks must be >= 1 tick, got {self.ticks.value}")

    def left_at(self, age: Ticks) -> DisplayName:
        return self.left_texts.text_of(Ticks(max(self.ticks.value - age.value, 0)), self.ticks)

    def has_run_out(self, age: Ticks) -> bool:
        return age >= self.ticks

    def require_run_out(self, age: Ticks) -> None:
        if not self.has_run_out(age):
            raise ItemHasNotRunOutException(f"lasts {self.ticks.value} ticks and is {age.value} ticks old")

    def ended_notice(self) -> TextAboutPeople:
        return TextWithUnassignedPeople.literal(self.ended_text.text).about({})


@final
@dataclass(frozen=True)
class LastsIndefinitely:
    def has_run_out(self, age: Ticks) -> bool:
        return False

    def left_at(self, age: Ticks) -> DisplayName | None:
        return None

    def require_run_out(self, age: Ticks) -> None:
        raise ItemDoesNotRunOutException(f"lasts indefinitely and is {age.value} ticks old")

    def ended_notice(self) -> TextAboutPeople:
        raise ItemDoesNotRunOutException("lasts indefinitely, so it has no text for running out")


@final
@dataclass(frozen=True)
class ItemSpecDeclaration:
    item_spec_id: ItemSpecId
    name: DisplayName
    description: DescriptionText
    state_keys: tuple[ItemStateKeyDeclaration, ...]
    lights_up: LitWhen | NotALightSource
    hands_needed: HandsNeeded
    lasts: Lasts | LastsIndefinitely

    def __post_init__(self) -> None:
        require_own_distinct_keys(
            self.item_spec_id,
            [state_key.item_spec_id for state_key in self.state_keys],
            [state_key.key for state_key in self.state_keys],
        )
        if isinstance(self.lights_up, LitWhen):
            self._require_light_key(self.lights_up)

    def _require_light_key(self, lit_when: LitWhen) -> None:
        state_key = next((state_key for state_key in self.state_keys if state_key.key == lit_when.key), None)
        if state_key is None:
            raise LightKeyNotDeclaredException(
                f"{self.item_spec_id.value} lights up by {lit_when.key.value}, which it does not declare"
            )
        if not state_key.kind.accepts(lit_when.value):
            raise StateValueMismatchesKindException(
                f"{self.item_spec_id.value} lights up at {lit_when.value!r}, which does not fit {state_key.kind!r}"
            )
