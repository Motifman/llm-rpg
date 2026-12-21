"""並べて考えているときに誰かの手で世界が終わっても、まだ考えていた人が、最後に起きたことを覚えて離れることを、本物の run の配線で保証する (#2432)。"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlayResult
from ai_rpg_world.game_world.domain.person import PersonOutcomeDecidedEvent
from ai_rpg_world.play_session.application.play_rounds import WorldEnded
from tests.experiment.infrastructure.station_drill_near_the_end import (
    ENDING,
    PEOPLE,
    finish_the_last_task,
    is_mori,
    memories,
    speak,
    station_drill_one_step_before_the_end,
)

_LAST_ACT = "気象記録簿へ"
_UNSAID = "捨てられるはずのひとこと"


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
        if is_mori(messages):
            return finish_the_last_task()
        if self._others_wait:
            assert self._world_ended.wait(10), "the world did not end while the others were choosing"
        return speak(_UNSAID)


def _play_until_mori_ends_the_world(
    folder: Path, episode_writer: ScriptedEpisodeWriter, *, at_once: bool
) -> GameWorldPlayResult:
    choosing = _MoriFinishesTheLastTask(others_wait_for_the_end=at_once)
    play = station_drill_one_step_before_the_end(folder, choosing, episode_writer, at_once=at_once)
    play.watch_committed_events(choosing)
    return play.play()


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
        assert len(result.stopped.discarded) == PEOPLE - 1
        remembered = memories(tmp_path)
        assert [sum(ENDING in text for text in texts) for texts, _ in remembered.values()] == [1] * PEOPLE
        assert [ENDING in events_text for _, events_text in episode_writer.written] == [True] * PEOPLE
        assert all(ENDING in episodes for _, episodes in remembered.values())

    def test_what_was_held_is_received_in_the_order_it_happened_and_leaves_the_world_file(self, tmp_path: Path) -> None:
        """モリの転記を見た人には、転記、結末の順に 1 回ずつ届く。world.sqlite には、預かった観測も考え中の人も残らない。"""
        _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=True)

        witnesses = [
            [text for text in texts if _LAST_ACT in text or ENDING in text]
            for texts, _ in memories(tmp_path).values()
            if any(_LAST_ACT in text for text in texts)
        ]
        assert witnesses
        assert [[ENDING in text for text in texts] for texts in witnesses] == [[False, True]] * len(witnesses)
        assert _held_in_world_file(tmp_path) == {"choosing": [], "held": {}}

    def test_discarded_choices_never_reach_the_world(self, tmp_path: Path) -> None:
        """世界が終わったあとに返った 7 人の発言は、世界に送られず、誰の短期記憶にもエピソードにも入らない。"""
        result = _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=True)

        assert result.finished_turns == 1
        remembered = memories(tmp_path).values()
        assert not any(_UNSAID in text for texts, episodes in remembered for text in (*texts, episodes))

    def test_everyone_leaves_knowing_the_ending_once_when_taking_turns_one_by_one(self, tmp_path: Path) -> None:
        """1 人ずつ考えるときは、まだ考えていない 7 人には頼まず、結末は並べて考えるときと同じく 8 人の短期記憶に 1 回ずつ入る。"""
        result = _play_until_mori_ends_the_world(tmp_path, ScriptedEpisodeWriter(), at_once=False)

        assert result.stopped.reason == WorldEnded()
        assert len(result.stopped.discarded) == PEOPLE - 1
        assert not any(choice.exchange or choice.failure for choice in result.stopped.discarded)
        assert [sum(ENDING in text for text in texts) for texts, _ in memories(tmp_path).values()] == [1] * PEOPLE
