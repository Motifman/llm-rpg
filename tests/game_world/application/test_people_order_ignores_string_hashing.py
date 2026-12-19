"""同じ場所にいる人の並びが、文字列のハッシュの種 (PYTHONHASHSEED) に依らず、人の番号 (シナリオで宣言した順) で決まることを保証する。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).parents[3]

_OPEN_STATION_AND_LIST_PEOPLE = """
import json
from pathlib import Path

from ai_rpg_world.being.contract import PersonInText, TextWithPeople
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.domain.action.interaction_attempts import PersonInteractionAttempt
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, WorldId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

design = load_scenario(Path("data/scenarios/station_drill_v2.yaml")).design
world = WorldId("world")
store = SqliteWorldStore.create(
    ":memory:", world_id=world, scenario="station_drill_v2", scenario_hash="station_drill_v2",
    design=design, random=SeedableRandomSource(42),
)
OpenWorld(store)(OpenWorldCommand(world_id=world, design=design))
scope = CommandScope(store, CommittedEventsDistributor())
placed = [person.person for person in design.initial_world().people]


def name_everyone(session):
    for person in placed:
        session.people_register().name(person, DisplayName(person.value))


scope.run(name_everyone)
keeper = PersonId("kuze")
scene = DescribeScene(scope, design)(DescribeSceneCommand(keeper)).here.text
actions = ListAvailableActions(scope, design)(ListAvailableActionsCommand(keeper)).actions
print(json.dumps({
    "placed": [person.value for person in placed],
    "scene": scene.template.format(
        **{
            key: person.visible_name or person.appearance if isinstance(person, PersonInText) else "誰か"
            for key, person in scene.people.items()
        }
    ) if isinstance(scene, TextWithPeople) else scene,
    "targets": [
        action.attempt.target.value
        for action in actions
        if isinstance(action.attempt, PersonInteractionAttempt)
    ],
}, ensure_ascii=False))
"""


def _people_seen_by_kuze(hash_seed: str) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-c", _OPEN_STATION_AND_LIST_PEOPLE],
        cwd=_ROOT,
        env={**os.environ, "PYTHONHASHSEED": hash_seed},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


class TestPeopleOrderIgnoresStringHashing:
    """観測所 v2 を開いて集会室のクゼから見た人の並びが、ハッシュの種を変えても変わらないことを保証する。"""

    def test_scene_and_person_actions_are_the_same_under_every_hash_seed(self) -> None:
        """PYTHONHASHSEED を 1・2・3 にした 3 つの Python で観測所 v2 を開くと、クゼの場面の文 (人の名前を埋めたもの) と人への操作の相手の並びが 3 つとも同じになる。"""
        seen = [_people_seen_by_kuze(seed) for seed in ("1", "2", "3")]

        assert seen[1] == seen[0] and seen[2] == seen[0]

    def test_person_actions_follow_the_order_people_were_declared(self) -> None:
        """人への操作の相手は、シナリオで人を宣言した順 (人の番号の順) に並ぶ。"""
        seen = _people_seen_by_kuze("1")

        targets = list(dict.fromkeys(seen["targets"]))
        assert targets
        assert targets == [person for person in seen["placed"] if person in targets]
