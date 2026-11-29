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

_ROUTES: JsonUnion[object] = JsonUnion(
    JsonUnionMember.fieldless("seen_or_heard", SeenOrHeard()),
    JsonUnionMember.fieldless("told_or_written", ToldOrWritten()),
    JsonUnionMember.fieldless("own_body_state", OwnBodyState()),
    JsonUnionMember.fieldless("own_action", OwnAction()),
    JsonUnionMember.fieldless("environment_notice", EnvironmentNotice()),
)

_OBSERVATION_FIELDS = (
    "body",
    "route",
    "time",
    "subject_is_self",
    "subject_name",
    "source",
    "place",
    "addressed_to_self",
    "wants_wake",
    "body_if_subject_unknown",
    "withheld_if_subject_unknown",
    "order",
)


def _number_from_json(raw: object) -> float | int:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise StoredMementoUnreadableException(f"expected a number, got {raw!r}")
    # 桁の大きすぎる整数は、契約の型の有限の確かめ (math.isfinite) で OverflowError になるので、先に止める
    try:
        finite = math.isfinite(raw)
    except OverflowError:
        finite = False
    if not finite:
        raise StoredMementoUnreadableException(f"expected a finite number, got {raw!r}")
    return raw


def _known_or_null(value: object) -> object:
    """「不明」は null で書く。分かっている欄は空でない文字列か真偽値なので、null と重ならない。"""
    return None if value is UNKNOWN else value


def _time_to_json(time: ObservedTime) -> object:
    return {"display": time.display, "seconds": time.seconds}


def _time_from_json(raw: object) -> ObservedTime:
    fields = exact_fields(raw, ("display", "seconds"))
    return ObservedTime(
        display=json_str(fields["display"]), seconds=optional_from_json(fields["seconds"], _number_from_json)
    )


def _order_to_json(order: OccurrenceOrder | None) -> object:
    return None if order is None else {"environment": order.environment, "value": order.value}


def _order_from_json(raw: object) -> OccurrenceOrder:
    fields = exact_fields(raw, ("environment", "value"))
    return OccurrenceOrder(environment=json_str(fields["environment"]), value=_number_from_json(fields["value"]))


def _observation_to_json(observation: Observation) -> object:
    return {
        "body": observation.body,
        "route": _ROUTES.to_json(observation.route),
        "time": _time_to_json(observation.time),
        "subject_is_self": observation.subject_is_self,
        "subject_name": _known_or_null(observation.subject_name),
        "source": _known_or_null(observation.source),
        "place": _known_or_null(observation.place),
        "addressed_to_self": _known_or_null(observation.addressed_to_self),
        "wants_wake": observation.wants_wake,
        "body_if_subject_unknown": observation.body_if_subject_unknown,
        "withheld_if_subject_unknown": observation.withheld_if_subject_unknown,
        "order": _order_to_json(observation.order),
    }


def _observation_from_json(raw: object) -> Observation:
    fields = exact_fields(raw, _OBSERVATION_FIELDS)
    return Observation(
        body=json_str(fields["body"]),
        route=_ROUTES.from_json(fields["route"]),  # type: ignore[arg-type]
        time=_time_from_json(fields["time"]),
        subject_is_self=json_bool(fields["subject_is_self"]),
        subject_name=UNKNOWN if fields["subject_name"] is None else json_str(fields["subject_name"]),
        source=UNKNOWN if fields["source"] is None else json_str(fields["source"]),
        place=UNKNOWN if fields["place"] is None else json_str(fields["place"]),
        addressed_to_self=UNKNOWN if fields["addressed_to_self"] is None else json_bool(fields["addressed_to_self"]),
        wants_wake=optional_from_json(fields["wants_wake"], json_bool),
        body_if_subject_unknown=optional_str_from_json(fields["body_if_subject_unknown"]),
        withheld_if_subject_unknown=json_bool(fields["withheld_if_subject_unknown"]),
        order=optional_from_json(fields["order"], _order_from_json),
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
        "time": _time_to_json(taken.time),
        "order": _order_to_json(taken.order),
    }


def _taken_from_json(raw: object) -> AttemptTaken:
    fields = exact_fields(raw, ("call_id", "action_summary", "accepted", "time", "order"))
    return AttemptTaken(
        ActionTaken(
            call_id=json_str(fields["call_id"]),
            action_summary=optional_str_from_json(fields["action_summary"]),
            accepted=json_bool(fields["accepted"]),
            time=_time_from_json(fields["time"]),
            order=optional_from_json(fields["order"], _order_from_json),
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
    return {"turn": perception.turn, "observation": _observation_to_json(perception.observation)}


def _perception_from_json(raw: object) -> Perception:
    fields = exact_fields(raw, ("turn", "observation"))
    return Perception(turn=json_int(fields["turn"]), observation=_observation_from_json(fields["observation"]))


def _lapse_to_json(lapse: Lapse) -> object:
    return {
        "turn": lapse.turn,
        "body": lapse.body,
        "time": _time_to_json(lapse.time),
        "order": _order_to_json(lapse.order),
    }


def _lapse_from_json(raw: object) -> Lapse:
    fields = exact_fields(raw, ("turn", "body", "time", "order"))
    return Lapse(
        turn=json_int(fields["turn"]),
        body=json_str(fields["body"]),
        time=_time_from_json(fields["time"]),
        order=optional_from_json(fields["order"], _order_from_json),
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
    "written_in_episodes_until",
)


@final
class ShortTermMemoryCodec:
    kind = "short_term_memory"
    version = 1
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
            "written_in_episodes_until": memento.written_in_episodes_until,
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
            written_in_episodes_until=optional_from_json(fields["written_in_episodes_until"], json_int),
        )
