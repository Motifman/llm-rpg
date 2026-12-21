"""廃坑の山村 (`mine_village_v1`) の勝ち負けが、チーム単位で決まることを保証する。

設計は docs/mine_village_scenario_design.md の「人数と勝ち負け」: チームの 2 人とも
昇降機で脱出したチームの勝ち。寝返って 1 人だけ脱出しても、その人のチームは負け。
両方のチームが勝つ結果は無い。チームの書き方は design_decisions D1516。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"

_TEAM_OF = {"haru": "north", "mio": "north", "gen": "south", "sayo": "south"}


def _raw() -> dict[str, Any]:
    return json.loads(_SCENARIO.read_text(encoding="utf-8"))


class TestTeamsAreDeclaredWithoutRoles:
    """チームの所属を role 以外の欄で書き、勝ち負けをチームの勝利条件だけで決めることを保証する。"""

    def test_each_player_belongs_to_the_team_of_their_entrance(self) -> None:
        """北の竪坑口から入るハルとミオは team=north、南の横坑口から入るゲンとサヨは team=south を持ち、role は書かない。"""
        players = {p["id"]: p for p in _raw()["players"]}

        assert {sid: p["initial_state"]["team"] for sid, p in players.items()} == _TEAM_OF
        assert all("role" not in p["initial_state"] for p in players.values())

    def test_both_teams_win_only_when_all_members_escape(self) -> None:
        """北と南の 2 チームがあり、どちらも勝利条件は「チームの全員が RESCUED」の 1 つだけ。"""
        teams = _raw()["teams"]

        assert [(t["id"], t["member_state"], t["win"]) for t in teams] == [
            (team, {"team": team}, [{"type": "ALL_MEMBERS_HAVE_OUTCOME", "outcome": "RESCUED"}])
            for team in ("north", "south")
        ]

    def test_game_end_has_no_overall_win_or_lose(self) -> None:
        """全体の win / lose を置かず、終わりは全員の個人結果が決まったときだけ。締め切りの TICK_LIMIT を置かない。"""
        assert _raw()["game_end_conditions"] == {"end": [{"type": "ALL_PLAYER_OUTCOMES_RESOLVED"}]}
