from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, final

from ai_rpg_world.game_world.domain.perception.delivery_rank import Sense
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind

_ACT = StimulusKindInDeliveryOrder.ACT_OR_HAPPENING.name
_WALKED_IN = StimulusKindInDeliveryOrder.PERSON_WALKED_IN.name
_SPEECH = frozenset({ActionKind.SPEAK.value, ActionKind.INTRODUCE_SELF.value})


@final
@dataclass(frozen=True, kw_only=True)
class ToldOccurrence:
    """1 つの出来事について人ごとに届いた文と、受け取った人。同じ人に 2 つは入れない。"""

    world_round: int
    is_speech: bool
    stands_out: bool
    people_by_text: dict[str, set[str]]
    heard_only: frozenset[str]
    names_reader: frozenset[str]

    @property
    def people(self) -> set[str]:
        return set().union(*self.people_by_text.values())

    @property
    def text(self) -> str:
        return max(self.people_by_text, key=self._tells_better)

    def _tells_better(self, text: str) -> tuple[bool, int, bool]:
        # 音だけで知った文 (「どこかで物音がした」) は、受け取った人が多くても何が起きたか分からない
        return text not in self.heard_only, len(self.people_by_text[text]), text not in self.names_reader


def _line(observation: Mapping[str, Any]) -> str:
    return f"[{observation['time']}] {observation['text']}"


def _is_outstanding(observation: Mapping[str, Any], by_person: bool) -> bool:
    # 書かなければ salience は notable になり、歩いて去るだけの動作にも付く。人の動作は、流れの表にその人の手として出ている
    seen_acting = observation["route"] == "seen_or_heard" and (
        observation["kind"] == _WALKED_IN or (by_person and observation["kind"] == _ACT)
    )
    return bool(observation["stands_out"]) and not seen_acting


def occurrences_in(row: Mapping[str, Any]) -> Sequence[ToldOccurrence]:
    """同じ行為や出来事から同じ人に 2 つ届いた文は、別のことを伝えている。1 人に 1 つずつなら、同じことの人ごとの言い方とみる。"""
    people_by_text: dict[tuple[str, bool], set[str]] = defaultdict(set)
    by_person = row["action_kind"] is not None
    for one in row["observations"]:
        if one["route"] != "own_action":
            people_by_text[_line(one), _is_outstanding(one, by_person)].add(one["person_id"])
    heard_only = frozenset(_line(one) for one in row["observations"] if one["sense"] == Sense.SOUND.name)
    names_reader = frozenset(_line(one) for one in row["observations"] if one["names_reader"])
    occurrences: list[ToldOccurrence] = []
    for (text, stands_out), people in people_by_text.items():
        same = next((one for one in occurrences if one.stands_out == stands_out and not one.people & people), None)
        if same is not None:
            same.people_by_text[text] = people
            continue
        occurrences.append(
            ToldOccurrence(
                world_round=row["world_tick"] + 1,
                is_speech=row["action_kind"] in _SPEECH,
                stands_out=stands_out,
                people_by_text={text: people},
                heard_only=heard_only,
                names_reader=names_reader,
            )
        )
    return occurrences
