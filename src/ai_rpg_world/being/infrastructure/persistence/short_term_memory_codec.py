from __future__ import annotations

import math
from collections.abc import Mapping
from typing import final

from ai_rpg_world.being.contract import (
    UNKNOWN,
    ActionTaken,
    AgentMove,
    EnvironmentNotice,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    OwnBodyState,
    SeenOrHeard,
    ToldOrWritten,
)
from ai_rpg_world.being.contract.agent_move import FrozenJsonObject, JsonValue
from ai_rpg_world.being.contract_json.observation_json import (
    observation_from_json,
    observation_to_json,
    observed_time_from_json,
    observed_time_to_json,
    occurrence_order_from_json,
    occurrence_order_to_json,
)
from ai_rpg_world.being.domain.old_world_preformatted_line import OldWorldPreformattedLine
from ai_rpg_world.being.domain.short_term_memory import (
    Attempt,
    AttemptNotAnsweredYet,
    AttemptResponse,
    AttemptTaken,
    AwaitedBackstory,
    Backstory,
    Experience,
    Lapse,
    Perception,
    ShortTermMemoryMemento,
)
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json, optional_str_from_json
from ai_rpg_world.persistence.json_parts import (
    JsonUnion,
    JsonUnionMember,
    exact_fields,
    json_bool,
    json_int,
    json_str,
    optional_from_json,
    ordered_items,
)
from ai_rpg_world.persistence.stored_memento_exception import (
    MementoNotStorableException,
    StoredMementoUnreadableException,
)


def _thawed(value: JsonValue) -> object:
    if isinstance(value, FrozenJsonObject):
        return {name: _thawed(item) for name, item in value.items()}
    if isinstance(value, tuple):
        return [_thawed(item) for item in value]
    return value


def _move_to_json(move: AgentMove) -> object:
    return {
        "call_id": move.call_id,
        "tool_name": move.tool_name,
        "arguments": _thawed(FrozenJsonObject(move.arguments)),
        "expectation": move.expectation,
        "inner_thought": move.inner_thought,
    }


def _move_from_json(raw: object) -> AgentMove:
    fields = exact_fields(raw, ("call_id", "tool_name", "arguments", "expectation", "inner_thought"))
    arguments = fields["arguments"]
    if not isinstance(arguments, Mapping):
        raise StoredMementoUnreadableException(f"expected an object of arguments, got {arguments!r}")
    return AgentMove(
        call_id=json_str(fields["call_id"]),
        tool_name=json_str(fields["tool_name"]),
        arguments=arguments,
        expectation=optional_str_from_json(fields["expectation"]),
        inner_thought=optional_str_from_json(fields["inner_thought"]),
    )


def _taken_to_json(response: AttemptTaken) -> object:
    taken = response.taken
    return {
        "call_id": taken.call_id,
        "action_summary": taken.action_summary,
        "accepted": taken.accepted,
        "time": observed_time_to_json(taken.time),
        "order": occurrence_order_to_json(taken.order),
    }


def _taken_from_json(raw: object) -> AttemptTaken:
    fields = exact_fields(raw, ("call_id", "action_summary", "accepted", "time", "order"))
    return AttemptTaken(
        ActionTaken(
            call_id=json_str(fields["call_id"]),
            action_summary=optional_str_from_json(fields["action_summary"]),
            accepted=json_bool(fields["accepted"]),
            time=observed_time_from_json(fields["time"]),
            order=optional_from_json(fields["order"], occurrence_order_from_json),
        )
    )


def _old_world_line_to_json(line: OldWorldPreformattedLine) -> object:
    """古い世界の 1 手の返事は、新しい世界の保存先には来ない。古い世界は SQLite を使わず、型ごと #2236 で消える。"""
    raise MementoNotStorableException("an old world line is not stored by the new store")


def _old_world_line_from_json(raw: object) -> OldWorldPreformattedLine:
    raise StoredMementoUnreadableException("an old world line is not read by the new store")


_RESPONSES: JsonUnion[AttemptResponse] = JsonUnion(
    JsonUnionMember("taken", AttemptTaken, _taken_to_json, _taken_from_json),
    JsonUnionMember.fieldless("not_answered_yet", AttemptNotAnsweredYet()),
    JsonUnionMember("old_world_line", OldWorldPreformattedLine, _old_world_line_to_json, _old_world_line_from_json),
)


def _attempt_to_json(attempt: Attempt) -> object:
    return {
        "turn": attempt.turn,
        "move": _move_to_json(attempt.move),
        "response": _RESPONSES.to_json(attempt.response),
        "memo_rejections": list(attempt.memo_rejections),
        "call_text": attempt.call_text,
    }


def _attempt_from_json(raw: object) -> Attempt:
    fields = exact_fields(raw, ("turn", "move", "response", "memo_rejections", "call_text"))
    return Attempt(
        turn=json_int(fields["turn"]),
        move=_move_from_json(fields["move"]),
        response=_RESPONSES.from_json(fields["response"]),
        memo_rejections=ordered_items(fields["memo_rejections"], json_str),
        call_text=optional_str_from_json(fields["call_text"]),
    )


def _perception_to_json(perception: Perception) -> object:
    return {"turn": perception.turn, "observation": observation_to_json(perception.observation)}


def _perception_from_json(raw: object) -> Perception:
    fields = exact_fields(raw, ("turn", "observation"))
    return Perception(turn=json_int(fields["turn"]), observation=observation_from_json(fields["observation"]))


def _lapse_to_json(lapse: Lapse) -> object:
    return {
        "turn": lapse.turn,
        "body": lapse.body,
        "time": observed_time_to_json(lapse.time),
        "order": occurrence_order_to_json(lapse.order),
    }


def _lapse_from_json(raw: object) -> Lapse:
    fields = exact_fields(raw, ("turn", "body", "time", "order"))
    return Lapse(
        turn=json_int(fields["turn"]),
        body=json_str(fields["body"]),
        time=observed_time_from_json(fields["time"]),
        order=optional_from_json(fields["order"], occurrence_order_from_json),
    )


_EXPERIENCES: JsonUnion[Experience] = JsonUnion(
    JsonUnionMember("perception", Perception, _perception_to_json, _perception_from_json),
    JsonUnionMember("attempt", Attempt, _attempt_to_json, _attempt_from_json),
    JsonUnionMember("lapse", Lapse, _lapse_to_json, _lapse_from_json),
)


def _backstory_to_json(backstory: Backstory) -> object:
    return {
        "flow": backstory.flow,
        "mood": backstory.mood,
        "written_turn": backstory.written_turn,
        "until_turn": backstory.until_turn,
    }


def _backstory_from_json(raw: object) -> Backstory:
    fields = exact_fields(raw, ("flow", "mood", "written_turn", "until_turn"))
    return Backstory(
        flow=json_str(fields["flow"]),
        mood=json_str(fields["mood"]),
        written_turn=json_int(fields["written_turn"]),
        until_turn=json_int(fields["until_turn"]),
    )


def _span_from_json(raw: object) -> TurnSpan:
    fields = exact_fields(raw, ("first_turn", "until_turn"))
    return TurnSpan(first_turn=json_int(fields["first_turn"]), until_turn=json_int(fields["until_turn"]))


def _awaited_from_json(raw: object) -> AwaitedBackstory:
    fields = exact_fields(raw, ("until_turn", "since_turn"))
    return AwaitedBackstory(until_turn=json_int(fields["until_turn"]), since_turn=json_int(fields["since_turn"]))


_FIELDS = (
    "being_id",
    "experiences",
    "backstories",
    "recent_from",
    "awaiting",
    "awaited_backstory",
    "written_in_episodes",
)


@final
class ShortTermMemoryCodec:
    kind = "short_term_memory"
    version = 2
    memento_type = ShortTermMemoryMemento

    def to_json(self, memento: ShortTermMemoryMemento) -> object:
        awaited = memento.awaited_backstory
        return {
            "being_id": memento.being_id.value,
            "experiences": [_EXPERIENCES.to_json(e) for e in memento.experiences],
            "backstories": [_backstory_to_json(b) for b in memento.backstories],
            "recent_from": memento.recent_from,
            "awaiting": None if memento.awaiting is None else _attempt_to_json(memento.awaiting),
            "awaited_backstory": None
            if awaited is None
            else {"until_turn": awaited.until_turn, "since_turn": awaited.since_turn},
            "written_in_episodes": [
                {"first_turn": span.first_turn, "until_turn": span.until_turn}
                for span in memento.written_in_episodes.spans
            ],
        }

    def from_json(self, raw: object) -> ShortTermMemoryMemento:
        fields = exact_fields(raw, _FIELDS)
        return ShortTermMemoryMemento(
            being_id=being_id_from_json(fields["being_id"]),
            experiences=ordered_items(fields["experiences"], _EXPERIENCES.from_json),
            backstories=ordered_items(fields["backstories"], _backstory_from_json),
            recent_from=json_int(fields["recent_from"]),
            awaiting=optional_from_json(fields["awaiting"], _attempt_from_json),
            awaited_backstory=optional_from_json(fields["awaited_backstory"], _awaited_from_json),
            written_in_episodes=TurnsWrittenInEpisodes(ordered_items(fields["written_in_episodes"], _span_from_json)),
        )
