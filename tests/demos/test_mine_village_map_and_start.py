"""廃坑の山村 (`mine_village_v1`) の地図と開始の状態が、設計どおりであることを保証する。

設計は docs/mine_village_scenario_design.md、座標とつなぎ方の正は
docs/mine_village_map.json。2 チームは互いの存在を知らずに始まるので、
相手の名前や役の内訳がプロンプトに出る経路をシナリオの側で塞いでいることも見る。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.infrastructure.scenario.spot_map_validator import (
    KeySpotRequirement,
    MapValidationConfig,
    validate_spot_map,
)

_REPO = Path(__file__).resolve().parents[2]
_SCENARIO = _REPO / "data" / "scenarios" / "mine_village_v1.json"
_MAP = _REPO / "docs" / "mine_village_map.json"

_TEAMS = {
    "north": {"spawn": "north_shaft_head", "players": ("haru", "mio")},
    "south": {"spawn": "south_adit_mouth", "players": ("gen", "sayo")},
}
_KEY_SPOTS = ("lift_landing", "machine_room", "company_office")


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def scenario() -> dict[str, Any]:
    return _load(_SCENARIO)


@pytest.fixture(scope="module")
def skeleton() -> dict[str, Any]:
    return _load(_MAP)


def _team_of(string_id: str) -> str:
    return next(team for team, t in _TEAMS.items() if string_id in t["players"])


def _names(raw: dict[str, Any]) -> dict[str, str]:
    return {p["id"]: p["name"] for p in raw["players"]}


class TestMapFollowsTheSkeleton:
    """シナリオの spot と通路が、検算済みの骨組みと同じ配置・つなぎ方であることを保証する。"""

    def test_spots_have_the_skeleton_ids_and_positions(self, scenario, skeleton) -> None:
        """21 か所の id と座標が docs/mine_village_map.json と一致する。"""
        expected = {s["id"]: s["position"] for s in skeleton["spots"]}
        actual = {s["id"]: s["position"] for s in scenario["spots"]}

        assert len(expected) == 21
        assert {k: (float(v["x"]), float(v["y"])) for k, v in actual.items()} == {
            k: (float(v["x"]), float(v["y"])) for k, v in expected.items()
        }

    def test_connections_join_the_same_spots_in_the_same_ticks(self, scenario, skeleton) -> None:
        """31 本の通路が、骨組みと同じ id・両端・移動 tick を持つ。"""

        def shape(raw: dict[str, Any]) -> dict[str, tuple[str, str, int]]:
            return {c["id"]: (c["from"], c["to"], int(c["travel_ticks"])) for c in raw["connections"]}

        assert len(skeleton["connections"]) == 31
        assert shape(scenario) == shape(skeleton)

    def test_every_connection_can_be_walked_both_ways(self, scenario) -> None:
        """一方通行の通路は置かない。閉じ込めは閂と水で作る。"""
        assert all(c.get("is_bidirectional", True) for c in scenario["connections"])

    @pytest.mark.parametrize("team", sorted(_TEAMS))
    def test_spot_map_validator_passes_from_each_team_start(self, scenario, team) -> None:
        """各チームの開始地点から、乗り場・機械室・事務所を重要地点として、警告も誤りに数える厳しい判定 (strict) で検査して ok になる。

        竪坑と横坑は地下を横にずらして描いたので、座標の距離と移動 tick が食い違う。
        この 2 本の食い違いは除いて見る。
        中層の分岐を失うと掘り場が切り離される警告も、意図した行き止まりなので除く。
        """
        vertical = {"north_shaft", "south_adit"}

        result = validate_spot_map(
            scenario,
            MapValidationConfig(
                start_spot_id=_TEAMS[team]["spawn"],
                key_spots=tuple(KeySpotRequirement(s, "error") for s in _KEY_SPOTS),
                strict=True,
                distance_to_tick_ratio=2.0,
            ),
        )

        unexpected = [
            i
            for i in result.errors + result.warnings
            if not (i.code == "TRAVEL_TICKS_DISTANCE_MISMATCH" and i.connection in vertical)
            and not (i.code == "ARTICULATION_SPOT" and i.spots == ("mid_junction",))
        ]
        excused_mismatches = sorted(i.connection for i in result.warnings if i.code == "TRAVEL_TICKS_DISTANCE_MISMATCH")
        assert result.ok, result.errors
        assert unexpected == []
        assert excused_mismatches == sorted(vertical)


class TestTeamsStartApartAndUnaware:
    """2 チームが別々の入口から、互いを知らずに始まることを保証する。"""

    def test_knows_at_start_lists_only_the_teammate(self, scenario) -> None:
        """各プレイヤーの knows_at_start は、同じチームのもう 1 人だけを並べる。"""
        for player in scenario["players"]:
            team = _TEAMS[_team_of(player["id"])]["players"]
            assert player["knows_at_start"] == [p for p in team if p != player["id"]]


class TestScenarioDoesNotRevealTheOtherTeam:
    """相手の存在を伏せるために、シナリオの側で決めることを守っていることを保証する。"""

    def test_no_second_role_and_no_duty(self, scenario) -> None:
        """initial_state.role は 2 種類以上にせず、duty を使わない。役の内訳や担当が全員に出るため。"""
        roles = {p.get("initial_state", {}).get("role") for p in scenario["players"]} - {None}

        assert len(roles) <= 1
        assert all("duty" not in p.get("initial_state", {}) for p in scenario["players"])
        assert "mutually_known_roles" not in scenario
        assert "role_personas" not in scenario

    def test_no_meeting_sns_or_shared_market(self, scenario) -> None:
        """meeting・SNS・共有の市場を宣言しない。全員が同じ場に集まる経路になるため。"""
        assert not scenario.get("meeting", {}).get("enabled", False)
        assert not {"sns", "market", "markets", "market_boards", "merchants"} & scenario.keys()

    def test_death_is_not_announced_to_everyone(self, scenario) -> None:
        """遠くで倒れた人の気配を全員に流さない。流すと、知らない誰かがいると分かる。"""
        assert scenario["death"]["announce_globally"] is False

    def test_persona_intro_and_objective_never_mention_the_other_team(self, scenario) -> None:
        """persona・目的・概要に、相手チームの名前も、別のチームがいることも書かない。"""
        names = _names(scenario)
        public = "\n".join(
            [scenario["metadata"].get("llm_public_intro", ""), scenario["metadata"].get("llm_objective_text", "")]
        )
        assert [n for n in names.values() if n in public] == []
        for player in scenario["players"]:
            own = player["persona_prompt"] + "\n" + player.get("objective", "")
            mine = _team_of(player["id"])
            others = [names[p] for t, v in _TEAMS.items() if t != mine for p in v["players"]]
            assert [n for n in others if n in own] == [], player["id"]
        for text in [public] + [p["persona_prompt"] + p.get("objective", "") for p in scenario["players"]]:
            assert "チーム" not in text
            assert "相手" not in text
