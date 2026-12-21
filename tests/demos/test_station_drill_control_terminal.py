"""制御端末による遠隔妨害と、現地での停電復旧が一続きになることを保証する。"""

from __future__ import annotations

import json
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"
_ROOMS = (
    "observatory",
    "medbay",
    "greenhouse",
    "comms",
    "fuel_bay",
    "hall",
    "corridor",
    "storage",
    "machine_room",
)


def _scenario() -> dict:
    return json.loads(_DRILL.read_text(encoding="utf-8"))


def test_sabotage_keeps_the_world_design_asymmetric() -> None:
    """停電は一操作で9室へ効き、灯りは2個だけで、復旧には現地移動を要する。"""
    data = _scenario()
    terminal = next(item for item in data["item_specs"] if item["id"] == "control_terminal")
    blackout = next(action for action in terminal["interactions"] if action["action_name"] == "cut_power")
    bulkhead = next(action for action in terminal["interactions"] if action["action_name"] == "seal_bulkhead")
    frozen = next(action for action in terminal["interactions"] if action["action_name"] == "freeze_fuel")
    affected_spots = {
        effect["parameters"]["target_spot"]
        for effect in blackout["effects"]
        if effect["effect_type"] == "CHANGE_ATMOSPHERE"
    }
    storage = next(spot for spot in data["spots"] if spot["id"] == "storage")
    lantern_case = next(obj for obj in storage["interior"]["objects"] if obj["id"] == "emergency_lantern_case")
    machine_room = next(spot for spot in data["spots"] if spot["id"] == "machine_room")
    restore_panel = next(obj for obj in machine_room["interior"]["objects"] if obj["id"] == "main_distribution_panel")

    assert affected_spots == set(_ROOMS)
    assert blackout["cooldown_ticks"] == 25
    assert bulkhead["cooldown_ticks"] == 10
    assert frozen["cooldown_ticks"] == 25
    assert blackout["cooldown_group"] == frozen["cooldown_group"]
    assert "cooldown_group" not in bulkhead
    assert {
        blackout["cooldown_scope"],
        bulkhead["cooldown_scope"],
        frozen["cooldown_scope"],
    } == {"world"}
    assert lantern_case["state"]["lanterns_remaining"] == 2 < len(affected_spots)
    assert restore_panel["interactions"][0]["action_name"] == "restore_power"
    assert machine_room["id"] != "hall"  # 全員の開始地点から移動が必要
    assert {player["spawn_spot"] for player in data["players"]} == {"hall"}


def test_remote_bulkhead_closes_both_observatory_passages() -> None:
    """端末は観測室の隔壁盤へ記録し、二本を同じ4手番だけ閉じる。"""
    data = _scenario()
    terminal = next(item for item in data["item_specs"] if item["id"] == "control_terminal")
    action = next(action for action in terminal["interactions"] if action["action_name"] == "seal_bulkhead")
    record = next(effect for effect in action["effects"] if effect["effect_type"] == "RECORD_OBJECT_STATE_TICK")
    observatory = next(spot for spot in data["spots"] if spot["id"] == "observatory")
    panel = next(obj for obj in observatory["interior"]["objects"] if obj["id"] == "bulkhead_panel")
    bindings = data["reactive_bindings"]["passages"]

    assert record["parameters"] == {
        "target_object": "bulkhead_panel",
        "state_key": "sealed_at_tick",
    }
    assert panel["interactions"] == []
    assert {binding["target"] for binding in bindings} == {
        "observatory_to_medbay",
        "observatory_to_comms",
    }
    assert all(binding["predicate"]["children"][0]["ticks_offset"] == 4 for binding in bindings)


def test_inert_bulkhead_panel_does_not_advertise_a_local_control() -> None:
    """操作を失った隔壁盤は、手元で隔壁を降ろせる物体だと宣伝しない。"""
    data = _scenario()
    observatory = next(spot for spot in data["spots"] if spot["id"] == "observatory")
    panel = next(obj for obj in observatory["interior"]["objects"] if obj["id"] == "bulkhead_panel")

    assert panel["interactions"] == []
    assert "非常時に扉を降ろす" not in panel["description"]
    assert "状態を示すだけ" in panel["description"]


def test_persona_text_avoids_known_tactical_phrases() -> None:
    """全 persona の全段落から既知の戦術語を除くが、未知の言い換えはレビューで見る。"""
    scenario = _scenario()
    forbidden_tactics = ("待つ", "待ち伏せ", "狙え", "走る", "決められる")

    for player in scenario["players"]:
        role = player["initial_state"]["role"]
        role_knowledge = "\n\n".join((player["persona_prompt"], scenario["role_personas"][role]))
        assert all(word not in role_knowledge for word in forbidden_tactics), player["id"]


def test_sabotage_hand_description_hides_role_names_and_declared_ticks() -> None:
    """端末の手札説明は役割名も待ち時間の数値も二重に宣言しない。"""
    scenario = _scenario()
    paragraph = next(
        part for part in scenario["role_personas"]["keeper"].split("\n\n") if "制御端末から、離れた場所にいても" in part
    )

    assert "keeper" not in paragraph
    assert "管理人" not in paragraph
    assert "10" not in paragraph
    assert "20" not in paragraph
    assert "25" not in paragraph


def test_old_sabotage_locations_have_no_operable_remnants() -> None:
    """旧四室配置には隔壁盤・通気口・旧接続の反応 binding を残さない。"""
    data = _scenario()
    objects_by_spot = {
        spot["id"]: {obj["id"] for obj in spot.get("interior", {}).get("objects", [])} for spot in data["spots"]
    }

    assert "bulkhead_panel" not in objects_by_spot["hall"]
    assert "observatory_vent" not in objects_by_spot["corridor"]
    assert "storage_vent" not in objects_by_spot["machine_room"]
    assert all(
        old_id not in object_ids
        for object_ids in objects_by_spot.values()
        for old_id in ("corridor_vent", "machine_room_vent")
    )
    assert "hall_to_corridor" not in {binding["target"] for binding in data["reactive_bindings"]["passages"]}
