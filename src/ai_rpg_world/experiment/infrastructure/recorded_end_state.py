from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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
    UNDECIDED = "決着なし"


@final
@dataclass(frozen=True, kw_only=True)
class EndOfPerson:
    fate: Fate
    outcome_id: str | None
    died_in_round: int | None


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
