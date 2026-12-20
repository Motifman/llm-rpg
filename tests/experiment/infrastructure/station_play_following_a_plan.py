"""run の配線 (GameWorldPlay) で観測所の点検 v2 を、決めた巡りに決めた人が操作する台本どおりに回す。"""

from __future__ import annotations

import hashlib
import re
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.start_play_session import StartPlaySessionCommand

_STATION_DRILL = Path(__file__).parents[3] / "data" / "scenarios" / "station_drill_v2.yaml"
EVERYONE = ("モリ", "セナ", "クゼ", "アオイ", "ハギ", "ユラ", "ジン", "サキ")

Plan = dict[tuple[int, str], dict[str, str]]


class PeopleFollowingThePlan(ActionChoosingCompletion):
    """``plan`` に書いた巡り (1 から数える) にその人が操作し、ほかの手番はつぶやく。届いたプロンプトを人ごとに残す。"""

    def __init__(self, plan: Plan) -> None:
        self._plan = plan
        self._murmurs = MurmuringActionChoosing()
        self._lock = threading.Lock()
        self.round_now: Callable[[], int]
        self._prompts: dict[str, list[str]] = {name: [] for name in EVERYONE}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        [name] = [name for name in EVERYONE if f"あなたは{name}、" in messages[0]["content"]]
        with self._lock:
            self._prompts[name].append(messages[-1]["content"])
            operation = self._plan.get((self.round_now(), name))
        if operation is None:
            return self._murmurs.choose_action(messages, tools, reasoning_off=reasoning_off)
        return ActionChoosingReply(tool_call=ToolCallReply("interact", dict(operation), call_id=f"{name}_operates"))

    def rounds_told(self, text: str) -> dict[str, list[int]]:
        """``text`` が届いた人と、プロンプトに書かれた、届いた巡り。"""
        line = re.compile(r"\[(\d+) ターン目\] " + re.escape(text))
        told = {
            name: sorted({int(at) for prompt in prompts for at in line.findall(prompt)})
            for name, prompts in self._prompts.items()
        }
        return {name: rounds for name, rounds in told.items() if rounds}


def _put_people_in_place(design: WorldDesign, places: Mapping[str, str], session: WorldSession) -> None:
    for person, place in places.items():
        session.aggregates().whereabouts().teleport(
            PersonBody(PersonId(person)), design.nouns.spot_of(SpotId(place)), session.clock().now()
        )


def play_station(
    people: PeopleFollowingThePlan,
    rounds: int,
    places: Mapping[str, str],
    *,
    folder: Path | None = None,
    resuming_after_ticks: int | None = None,
) -> None:
    """``places`` に書いた人をその場所に置いてから、観測所を ``rounds`` 巡り回す。"""
    scenario = load_scenario(_STATION_DRILL)
    resuming = resuming_after_ticks is not None
    play = GameWorldPlay(
        scenario_path=_STATION_DRILL,
        scenario=scenario,
        scenario_hash=hashlib.sha256(_STATION_DRILL.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=people,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
        world_path=None if folder is None else folder / "world.sqlite",
        beings_path=None if folder is None else folder / "beings.sqlite",
        resuming=resuming,
    )
    people.round_now = lambda: (play._last_tick or 0) + 1
    start = play._start

    def start_with_people_in_place(command: StartPlaySessionCommand) -> None:
        start(command)
        play._scope.run(lambda session: _put_people_in_place(scenario.design, places, session))

    play._start = start_with_people_in_place  # type: ignore[assignment]
    for _ in range(resuming_after_ticks or 0):
        AcceptWorldTimePassage(play._scope, scenario.design)(AcceptWorldTimePassageCommand())
    play.play()
