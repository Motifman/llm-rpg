from __future__ import annotations

import math

from ai_rpg_world.being.contract import (
    UNKNOWN,
    EnvironmentNotice,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    OwnBodyState,
    SeenOrHeard,
    ToldOrWritten,
)
from ai_rpg_world.being.contract_json.text_json import text_from_json, text_to_json
from ai_rpg_world.persistence.json_parts import (
    JsonUnion,
    JsonUnionMember,
    exact_fields,
    json_bool,
    json_str,
    optional_from_json,
)
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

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


def observed_time_to_json(time: ObservedTime) -> object:
    return {"display": time.display, "seconds": time.seconds}


def observed_time_from_json(raw: object) -> ObservedTime:
    fields = exact_fields(raw, ("display", "seconds"))
    return ObservedTime(
        display=json_str(fields["display"]), seconds=optional_from_json(fields["seconds"], _number_from_json)
    )


def occurrence_order_to_json(order: OccurrenceOrder | None) -> object:
    return None if order is None else {"environment": order.environment, "value": order.value}


def occurrence_order_from_json(raw: object) -> OccurrenceOrder:
    fields = exact_fields(raw, ("environment", "value"))
    return OccurrenceOrder(environment=json_str(fields["environment"]), value=_number_from_json(fields["value"]))


def observation_to_json(observation: Observation) -> object:
    return {
        "body": text_to_json(observation.body),
        "route": _ROUTES.to_json(observation.route),
        "time": observed_time_to_json(observation.time),
        "subject_is_self": observation.subject_is_self,
        "subject_name": _known_or_null(observation.subject_name),
        "source": _known_or_null(observation.source),
        "place": _known_or_null(observation.place),
        "addressed_to_self": _known_or_null(observation.addressed_to_self),
        "wants_wake": observation.wants_wake,
        "body_if_subject_unknown": observation.body_if_subject_unknown,
        "withheld_if_subject_unknown": observation.withheld_if_subject_unknown,
        "order": occurrence_order_to_json(observation.order),
    }


def observation_from_json(raw: object) -> Observation:
    fields = exact_fields(raw, _OBSERVATION_FIELDS)
    return Observation(
        body=text_from_json(fields["body"]),
        route=_ROUTES.from_json(fields["route"]),  # type: ignore[arg-type]
        time=observed_time_from_json(fields["time"]),
        subject_is_self=json_bool(fields["subject_is_self"]),
        subject_name=UNKNOWN if fields["subject_name"] is None else json_str(fields["subject_name"]),
        source=UNKNOWN if fields["source"] is None else json_str(fields["source"]),
        place=UNKNOWN if fields["place"] is None else json_str(fields["place"]),
        addressed_to_self=UNKNOWN if fields["addressed_to_self"] is None else json_bool(fields["addressed_to_self"]),
        wants_wake=optional_from_json(fields["wants_wake"], json_bool),
        body_if_subject_unknown=optional_from_json(fields["body_if_subject_unknown"], json_str),
        withheld_if_subject_unknown=json_bool(fields["withheld_if_subject_unknown"]),
        order=optional_from_json(fields["order"], occurrence_order_from_json),
    )
