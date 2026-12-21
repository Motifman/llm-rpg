from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.recent_events_text import experience_lines
from ai_rpg_world.being.contract import EnvironmentNotice
from ai_rpg_world.being.contract_json.observation_json import observation_from_json
from ai_rpg_world.being.domain.short_term_memory import Perception
from ai_rpg_world.game_world.domain.person.person_outcomes import Died, Undecided
from ai_rpg_world.game_world.infrastructure.persistence.person_outcomes_codec import PersonOutcomesCodec
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

_KNOWN_EXPERIENCES = frozenset({"perception", "attempt", "lapse"})
_UNREADABLE = (sqlite3.Error, StoredMementoUnreadableException, ValueError, LookupError, TypeError)


@final
class Fate(Enum):
    DIED = "死亡"
    REACHED_AN_OUTCOME_ALIVE = "生きて終わった"
    LEFT_BEFORE_THE_END = "途中で世界を離れた"
    UNDECIDED = "決着なし"


@final
@dataclass(frozen=True, kw_only=True)
class EndOfPerson:
    fate: Fate
    outcome_id: str | None
    died_in_round: int | None
    left_in_round: int | None = None


@final
@dataclass(frozen=True, kw_only=True)
class RememberedEvent:
    """run の終わりに短期記憶に残っていた出来事。``stands_out`` は、世界が手を止めさせるつもりで知らせたもの。"""

    text: str
    world_round: int | None
    stands_out: bool
    after_last_hand: bool


def events_in(lines: str) -> list[str]:
    return [event.strip() for event in re.split(r"^- (?=\[)", lines, flags=re.MULTILINE)[1:]]


def ends_of_people(world_sqlite: Path) -> Mapping[str, EndOfPerson] | None:
    """読めるだけの記録が無ければ None。"""
    try:
        outcomes = [
            PersonOutcomesCodec().from_json(state) for state in _states(world_sqlite, "world_state", "person_outcomes")
        ]
        died = {
            state["person"]: state["life_state"]["dead"]["died_at"] + 1
            for state in _states(world_sqlite, "world_state", "person_vitals")
            if "dead" in state["life_state"]
        }
    except _UNREADABLE:
        return None
    return {
        entry.person.value: EndOfPerson(
            fate=_fate(entry.outcome, entry.person.value in died),
            outcome_id=None if isinstance(entry.outcome, Died | Undecided) else entry.outcome.value,
            died_in_round=died.get(entry.person.value),
        )
        for memento in outcomes
        for entry in memento.outcomes
    } or None


def _fate(outcome: object, dead: bool) -> Fate:
    if dead or isinstance(outcome, Died):
        return Fate.DIED
    return Fate.UNDECIDED if isinstance(outcome, Undecided) else Fate.REACHED_AN_OUTCOME_ALIVE


def with_who_left_early(
    ends: Mapping[str, EndOfPerson],
    endings: Sequence[Mapping[str, Any]],
    remembered: Mapping[str, Sequence[RememberedEvent]],
) -> Mapping[str, EndOfPerson]:
    """世界が終わったときに一緒に結末が決まった人と、その前に離れた人を分ける。

    1 つの出来事で、側ごとに別の結末が付く終わり方がある。結末の種類ではなく、同じ出来事で決まったかで分ける。
    """
    ending = endings[-1]
    last_tick = ending.get("last_tick")
    if last_tick is None:
        return ends
    decided = _outcomes_in_order(endings)
    last_occurrence = decided[-1].occurrence if decided else None
    left_at = {one.person: one for one in decided or ()}
    told: dict[str, EndOfPerson] = {}
    for person, end in ends.items():
        told[person] = end
        if end.fate is not Fate.REACHED_AN_OUTCOME_ALIVE:
            continue
        if decided is None:
            # 世界を離れた人には、そのあと何も届かない
            known = [event.world_round for event in remembered.get(person, ()) if event.world_round is not None]
            left_in_round = max(known, default=None)
            with_the_last = True
        else:
            if person not in left_at:
                continue
            left_in_round = left_at[person].world_tick + 1
            with_the_last = left_at[person].occurrence == last_occurrence
        if left_in_round is None:
            continue
        stayed = ending.get("outcome") == "WORLD_ENDED" and with_the_last and left_in_round == last_tick + 1
        told[person] = replace(end, left_in_round=left_in_round, fate=end.fate if stayed else Fate.LEFT_BEFORE_THE_END)
    return told


@final
@dataclass(frozen=True, kw_only=True)
class _OutcomeOfTheLiving:
    person: str
    world_tick: int
    occurrence: tuple[int, int]


def _outcomes_in_order(endings: Sequence[Mapping[str, Any]]) -> Sequence[_OutcomeOfTheLiving] | None:
    """結末の決まった順。どれかの run に記録が無ければ None。"""
    recorded = [ending.get("outcomes_decided") for ending in endings]
    if any(rows is None for rows in recorded):
        return None
    # 出来事の番号は、再開した run ごとに 0 から付く
    return [
        _OutcomeOfTheLiving(
            person=row["person"], world_tick=row["world_tick"], occurrence=(run_number, row["occurrence"])
        )
        for run_number, rows in enumerate(recorded)
        for row in rows or ()
        if row["outcome_id"] is not None
    ]


def remembered_events(beings_sqlite: Path) -> Mapping[str, Sequence[RememberedEvent]] | None:
    """読めるだけの記録が無ければ None。"""
    try:
        return {
            state["being_id"]: _remembered(state["experiences"])
            for state in _states(beings_sqlite, "being_state", "short_term_memory")
        } or None
    except _UNREADABLE:
        return None


def _remembered(experiences: Sequence[Mapping[str, Any]]) -> Sequence[RememberedEvent]:
    if unknown := [sorted(experience) for experience in experiences if not _KNOWN_EXPERIENCES & experience.keys()]:
        raise LookupError(f"unknown experiences: {unknown}")
    last_hand = max((at for at, experience in enumerate(experiences) if "attempt" in experience), default=-1)
    return [
        event
        for at, experience in enumerate(experiences)
        if "perception" in experience
        for event in _perceived(experience["perception"], after_last_hand=at > last_hand)
    ]


def _perceived(perception: Mapping[str, Any], *, after_last_hand: bool) -> Sequence[RememberedEvent]:
    observation = observation_from_json(perception["observation"])
    lines = experience_lines([Perception(turn=perception["turn"], observation=observation)])
    return [
        RememberedEvent(
            text=text,
            world_round=None if observation.order is None else int(observation.order.value) + 1,
            stands_out=isinstance(observation.route, EnvironmentNotice) and observation.wants_wake is True,
            after_last_hand=after_last_hand,
        )
        for text in events_in(lines or "")
    ]


# 集約の読み手 (codec) は、ほかの欄が 1 つ増えただけで前の版の記録を断る。過去の run も読むため、使う欄だけを読む
def _states(path: Path, table: str, kind: str) -> Sequence[Mapping[str, Any]]:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return [json.loads(row[0]) for row in connection.execute(f"SELECT state FROM {table} WHERE kind = ?", (kind,))]
    finally:
        connection.close()
