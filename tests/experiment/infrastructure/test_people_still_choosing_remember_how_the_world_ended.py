"""並べて考えているときに誰かの手で世界が終わっても、まだ考えていた人が、最後に起きたことを覚えて離れることを、本物の run の配線で保証する (#2432)。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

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
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.experiment.infrastructure.game_world_play import (
    GameWorldPlay,
    GameWorldPlayResult,
    GameWorldWriters,
)
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import HappeningFired
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.person import PersonOutcomeDecidedEvent
from ai_rpg_world.game_world.domain.value_object import Count, ObjectId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.play_rounds import PlayStopped, WorldEnded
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
_ENDING = "点検が 12 件終わり"
_LAST_ACT = "気象記録簿へ"
_UNSAID = "捨てられるはずのひとこと"
_PEOPLE = 8


class _MoriFinishesTheLastTask(ActionChoosingCompletion):
    """モリは気象記録簿への転記をすぐ選ぶ。ほかの人は、世界が終わるまで考え続けてから、話すことを選ぶ。"""

    def __init__(self, *, others_wait_for_the_end: bool) -> None:
        self._others_wait = others_wait_for_the_end
        self._world_ended = threading.Event()

    def receive(self, events: Sequence[DomainEvent]) -> None:
        if any(isinstance(event, PersonOutcomeDecidedEvent) for event in events):
            self._world_ended.set()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        prompt = messages[0]["content"] + messages[1]["content"]
        if "モリ" in prompt and "観測所の気象観測員。" in prompt:
            return _calls("interact", {"target": "気象記録簿", "how": "気象記録簿へ転記する"})
        if self._others_wait:
            assert self._world_ended.wait(10), "the world did not end while the others were choosing"
        return _calls("speak", {"reach": "ふつうの声で話す", "content": _UNSAID})


def _calls(tool: str, arguments: dict[str, Any]) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=arguments, call_id="call"))


def _finish_all_tasks_but_the_last_step(design: WorldDesign, session: WorldSession) -> None:
    happening = HappeningFired(design.happenings()[0])
    for task in _TASKS_ALREADY_DONE:
        session.aggregates().flags().raise_flag(
            design.nouns.flag(f"task_{task}", DesignLocation("flag", task, "test")), happening
        )
    weather_log = design.nouns.object_of(ObjectId("weather_log"))
    (steps_done,) = weather_log.state_keys
    session.aggregates().object_state(weather_log.object_id).add_to_count(steps_done, Count(2))


def _play_until_mori_ends_the_world(
    folder: Path, episode_writer: ScriptedEpisodeWriter, *, at_once: bool
) -> GameWorldPlayResult:
    scenario = load_scenario(_STATION_DRILL)
    choosing = _MoriFinishesTheLastTask(others_wait_for_the_end=at_once)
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
    )
    play.watch_committed_events(choosing)
    start = play._start

    def start_one_step_before_the_end(command: StartPlaySessionCommand) -> None:
        start(command)
        play._scope.run(lambda session: _finish_all_tasks_but_the_last_step(scenario.design, session))

    play._start = start_one_step_before_the_end  # type: ignore[assignment]
    return play.play()


def _memories(folder: Path) -> dict[BeingId, tuple[list[str], str]]:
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


def _held_in_world_file(folder: Path) -> object:
    with sqlite3.connect(folder / "world.sqlite") as connection:
        (state,) = connection.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    return json.loads(state)["held"]


class TestPeopleStillChoosingRememberHowTheWorldEnded:
    """GameWorldPlay で、モリが最後の点検を終えて世界が終わったとき、ほかの 7 人の記憶に何が残るかを保証する。"""

    def test_everyone_leaves_knowing_the_ending_when_the_world_ends_while_they_choose(self, tmp_path: Path) -> None:
        """7 人が考えている間にモリの手で世界が終わると、7 人の選択は捨てられるが、結末は 8 人の短期記憶に 1 回ずつ入り、8 人のエピソードの材料にもなる。"""
        episode_writer = ScriptedEpisodeWriter()

        result = _play_until_mori_ends_the_world(tmp_path, episode_writer, at_once=True)

        assert result.stopped.reason == WorldEnded()
        assert len(result.stopped.discarded) == _PEOPLE - 1
        memories = _memories(tmp_path)
        assert [sum(_ENDING in text for text in texts) for texts, _ in memories.values()] == [1] * _PEOPLE
        assert [_ENDING in events_text for _, events_text in episode_writer.written] == [True] * _PEOPLE
        assert all(_ENDING in episodes for _, episodes in memories.values())

    def test_what_was_held_is_received_in_the_order_it_happened_and_leaves_the_world_file(self, tmp_path: Path) -> None:
        """モリの転記を見た人には、転記、結末の順に 1 回ずつ届く。world.sqlite には、預かった観測も考え中の人も残らない。"""
        _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=True)

        witnesses = [
            [text for text in texts if _LAST_ACT in text or _ENDING in text]
            for texts, _ in _memories(tmp_path).values()
            if any(_LAST_ACT in text for text in texts)
        ]
        assert witnesses
        assert [[_ENDING in text for text in texts] for texts in witnesses] == [[False, True]] * len(witnesses)
        assert _held_in_world_file(tmp_path) == {"choosing": [], "held": {}}

    def test_discarded_choices_never_reach_the_world(self, tmp_path: Path) -> None:
        """世界が終わったあとに返った 7 人の発言は、世界に送られず、誰の短期記憶にもエピソードにも入らない。"""
        result = _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=True)

        assert result.finished_turns == 1
        memories = _memories(tmp_path).values()
        assert not any(_UNSAID in text for texts, episodes in memories for text in (*texts, episodes))

    def test_everyone_leaves_knowing_the_ending_once_when_taking_turns_one_by_one(self, tmp_path: Path) -> None:
        """1 人ずつ考えるときは捨てる選択が無く、結末は今までどおり 8 人の短期記憶に 1 回ずつ入る。"""
        result = _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=False)

        assert result.stopped == PlayStopped(WorldEnded())
        assert [sum(_ENDING in text for text in texts) for texts, _ in _memories(tmp_path).values()] == [1] * _PEOPLE
