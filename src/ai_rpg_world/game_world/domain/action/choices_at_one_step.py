from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.game_world.domain.action.offered_action import OfferedStep, OfferedValue
from ai_rpg_world.game_world.domain.people import PersonRef
from ai_rpg_world.game_world.domain.people.person_ref import Unidentified
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.people.text_with_unassigned_people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName


@final
@dataclass(frozen=True)
class ChoicesAtOneStep:
    value: OfferedValue
    candidates: tuple[DisplayName | PersonRef, ...]
    left_out_means: DisplayName | None = None

    @classmethod
    def among(
        cls, value: OfferedValue, steps: Iterable[OfferedStep], left_out_means: DisplayName | None = None
    ) -> ChoicesAtOneStep:
        return cls(value, tuple(dict.fromkeys(step.candidate for step in steps)), left_out_means)

    def told_after(self, opening: str | TextWithAssignedPeople) -> str | TextWithPeople:
        # 書き違えた値は LLM が書いた文字なので、波括弧を人の置き場所と読まないよう文字として入れる
        if isinstance(opening, str):
            opening = TextWithUnassignedPeople.literal(opening).assign({})
        text = TextWithUnassignedPeople(opening.template).followed_by(
            TextWithUnassignedPeople.literal(f"「{self.value.label}」{self.value.listing_note}に選べるのは")
        )
        people: dict[str, PersonRef | Unidentified] = dict(opening.people)
        for index, candidate in enumerate(self.candidates):
            if isinstance(candidate, PersonRef):
                key = f"choice{index}"
                people[key] = candidate
                text = text.followed_by(TextWithUnassignedPeople(f"「{{{key}}}」"))
            else:
                text = text.followed_by(TextWithUnassignedPeople.literal(f"「{candidate.text}」"))
        if not self.candidates:
            text = text.followed_by(TextWithUnassignedPeople.literal(" (なし)"))
        if self.left_out_means is not None:
            left_out = self.value.told_left_out(self.left_out_means)
            text = text.followed_by(TextWithUnassignedPeople.literal(f" ({left_out})"))
        return text.followed_by(TextWithUnassignedPeople.literal("。")).assign(people).for_being()
