"""観測所の点検 v2 を、最後の点検の 1 手前から、本物の run の配線で始めるための道具。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.short_term_memory import Perception
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import HappeningFired
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.value_object import Count, ObjectId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.start_play_session import StartPlaySessionCommand

_STATION_DRILL = Path(__file__).parents[3] / "data" / "scenarios" / "station_drill_v2.yaml"
_TASKS_ALREADY_DONE = (
    "wind_instruments",
    "observation_records",
    "hygiene_supplies",
    "cultivation_stock",
    "grow_light_wiring",
    "mainland_radio",
    "heating_fuel",
    "fuel_pump",
    "first_aid",
    "cable_labels",
    "air_intake_flow",
)
ENDING = "点検が 12 件終わり"
PEOPLE = 8


def is_mori(messages: list[dict[str, str]]) -> bool:
    prompt = messages[0]["content"] + messages[1]["content"]
    return "モリ" in prompt and "観測所の気象観測員。" in prompt


def finish_the_last_task() -> ActionChoosingReply:
    return _calls("interact", {"target": "気象記録簿", "how": "気象記録簿へ転記する"})


def speak(words: str) -> ActionChoosingReply:
    return _calls("speak", {"reach": "ふつうの声で話す", "content": words})


def _calls(tool: str, arguments: dict[str, Any]) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=arguments, call_id="call"))


def raise_task_flags(design: WorldDesign, session: WorldSession, tasks: tuple[str, ...]) -> None:
    happening = HappeningFired(design.happenings()[0])
    for task in tasks:
        session.aggregates().flags().raise_flag(
            design.nouns.flag(f"task_{task}", DesignLocation("flag", task, "test")), happening
        )


def _finish_all_tasks_but_the_last_step(design: WorldDesign, session: WorldSession) -> None:
    raise_task_flags(design, session, _TASKS_ALREADY_DONE)
    weather_log = design.nouns.object_of(ObjectId("weather_log"))
    (steps_done,) = weather_log.state_keys
    session.aggregates().object_state(weather_log.object_id).add_to_count(steps_done, Count(2))


def station_drill_one_step_before_the_end(
    folder: Path,
    choosing: ActionChoosingCompletion,
    episode_writer: ScriptedEpisodeWriter,
    *,
    at_once: bool = True,
    resuming: bool = False,
) -> GameWorldPlay:
    scenario = load_scenario(_STATION_DRILL)
    play = GameWorldPlay(
        scenario_path=_STATION_DRILL,
        scenario=scenario,
        scenario_hash=hashlib.sha256(_STATION_DRILL.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing, episode_writer=episode_writer, backstory_writer=ScriptedBackstoryWriter()
        ),
        round_limit=3,
        world_path=folder / "world.sqlite",
        beings_path=folder / "beings.sqlite",
        turns_at_once=at_once,
        resuming=resuming,
    )
    start = play._start

    def start_one_step_before_the_end(command: StartPlaySessionCommand) -> None:
        start(command)
        play._scope.run(lambda session: _finish_all_tasks_but_the_last_step(scenario.design, session))

    play._start = start_one_step_before_the_end  # type: ignore[assignment]
    return play


def memories(folder: Path) -> dict[BeingId, tuple[list[str], str]]:
    """Being ごとの、短期記憶にある観測の文と、エピソードの本文を繋いだもの。"""
    store = SqliteBeingStore.open(folder / "beings.sqlite")
    try:
        being_ids = store.being_ids()
        session = store.session()
        remembered = {
            being_id: (
                [
                    str(experience.observation.body)
                    for experience in session.short_term_memories().get(being_id).recent()
                    if isinstance(experience, Perception)
                ],
                "\n".join(episode.body for episode in session.episodes().list_by_being(being_id)),
            )
            for being_id in being_ids
        }
        session.roll_back()
        return remembered
    finally:
        store.close()
