"""station_drill の燃料凍結が、全員を動かす時間制限つき協力妨害になることを保証する。"""

from __future__ import annotations

import json
import re
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


def test_alarm_minutes_match_the_declared_deadline_for_every_stage() -> None:
    """全警報の分表示は発火時点から締切までの残りtickを5分換算した値と一致する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    events = {event["id"]: event for event in raw["scenario_events"]}
    alarms = [event for event_id, event in events.items() if event_id.startswith("fuel_freeze_alarm_")]
    deadline = next(
        condition["ticks_offset"]
        for condition in events["fuel_freeze_deadline"]["conditions"]
        if condition["condition_type"] == "OBJECT_STATE_TICK_AT_LEAST"
    )

    assert deadline == 9
    for event in alarms:
        offset = next(
            condition["ticks_offset"]
            for condition in event["conditions"]
            if condition["condition_type"] == "OBJECT_STATE_TICK_AT_LEAST"
        )
        message = event["effects"][0]["parameters"]["message"]
        stated_minutes = int(re.search(r"(\d+) 分", message).group(1))
        assert stated_minutes == (deadline - offset) * 5

    gauge = next(
        obj
        for spot in raw["spots"]
        for obj in spot.get("interior", {}).get("objects", [])
        if obj["id"] == "fuel_pressure_gauge"
    )
    assert gauge["state_display"][0]["within_ticks"] == deadline


def test_valve_distance_matches_the_declared_three_tick_window() -> None:
    """弁間の距離と窓はともに3で、遠い側から先に動く段取りを要求する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    edges: dict[str, list[tuple[str, int]]] = {}
    for connection in raw["connections"]:
        edges.setdefault(connection["from"], []).append((connection["to"], connection["travel_ticks"]))
        if connection.get("is_bidirectional", False):
            edges.setdefault(connection["to"], []).append((connection["from"], connection["travel_ticks"]))
    costs = {"fuel_bay": 0}
    pending = [(0, "fuel_bay")]
    while pending:
        cost, spot = min(pending)
        pending.remove((cost, spot))
        if spot == "machine_room":
            break
        for neighbor, travel_ticks in edges.get(spot, ()):
            candidate = cost + travel_ticks
            if candidate < costs.get(neighbor, 10**9):
                costs[neighbor] = candidate
                pending.append((candidate, neighbor))
    distance = costs["machine_room"]
    group = next(group for group in raw["synchronized_action_groups"] if group["id"] == "restore_frozen_fuel")

    assert distance == group["window_ticks"] == 3
    assert len(group["required_action_names"]) == 2


def test_alarm_restoration_and_deadline_declare_all_player_turn_notifications() -> None:
    """四段警報・復旧・締切の宣言は、全員への通知と手番予約の対象を指定する。"""
    raw = json.loads(_DRILL.read_text(encoding="utf-8"))
    events = {event["id"]: event for event in raw["scenario_events"]}

    for event_id in (
        "fuel_freeze_alarm_40_minutes",
        "fuel_freeze_alarm_30_minutes",
        "fuel_freeze_alarm_20_minutes",
        "fuel_freeze_alarm_10_minutes",
        "fuel_freeze_restored",
        "fuel_freeze_deadline",
    ):
        observation = events[event_id]["observation"]
        assert observation["recipients"] == "all_players"
        assert observation["schedules_turn"] is True
