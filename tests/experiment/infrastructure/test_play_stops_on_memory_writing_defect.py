from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemoryCommand
from ai_rpg_world.being.application.handlers.write_episodes_handler import WriteEpisodesHandler
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingDefect
from ai_rpg_world.being.domain import short_term_memory
from ai_rpg_world.being.domain.episode import Episode
from ai_rpg_world.being.domain.episode_writer import EpisodeContents, EpisodeWriter
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import (
    GameWorldPlay,
    GameWorldWriters,
    ResumeRefusedError,
)
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import (
    STOP_AT_ROUND_LIMIT_BY_ENDING,
    STOP_AT_ROUND_LIMIT_BY_INTERRUPTING,
    GameWorldPlaySettings,
)
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"


@pytest.fixture(autouse=True)
def _range_filled_every_two_turns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(short_term_memory, "RECENT_TURNS", 2)
    monkeypatch.setattr(short_term_memory, "FOLD_TURNS", 1)


def _play(
    folder: Path,
    *,
    round_limit: int,
    episode_writer: EpisodeWriter | None = None,
    choosing: MurmuringActionChoosing | None = None,
    wait_limit_seconds: float = 5.0,
    stop_at_round_limit: str = STOP_AT_ROUND_LIMIT_BY_ENDING,
    resuming: bool = False,
) -> GameWorldPlay:
    return GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(
            writing_wait_limit_seconds=wait_limit_seconds, stop_at_round_limit=stop_at_round_limit
        ),
        writers=GameWorldWriters(
            action_choosing=choosing or MurmuringActionChoosing(),
            episode_writer=episode_writer or ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=round_limit,
        world_path=folder / "world.sqlite",
        beings_path=folder / "beings.sqlite",
        resuming=resuming,
    )


def _stopped_as(folder: Path) -> object:
    with sqlite3.connect(folder / "world.sqlite") as connection:
        (state,) = connection.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    return json.loads(state)["stopped_as"]


def _episodes(folder: Path) -> list[list[Episode]]:
    store = SqliteBeingStore.open(folder / "beings.sqlite")
    try:
        being_ids = sorted(store.being_ids(), key=lambda being_id: being_id.value)
        session = store.session()
        episodes = [list(session.episodes().list_by_being(being_id)) for being_id in being_ids]
        session.roll_back()
        return episodes
    finally:
        store.close()


def _is_background() -> bool:
    return threading.current_thread() is not threading.main_thread()


class _BreaksInBackgroundAfterEveryoneLeft(ScriptedEpisodeWriter):
    """裏の書き起こしは、4 人とも離れるときの書き起こしを終えるまで返らず、そのあと不具合で落ちる。"""

    def __init__(self) -> None:
        super().__init__()
        self._everyone_left = threading.Event()

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        if _is_background():
            self._everyone_left.wait(5)
            raise KeyError("a bug in our code")
        contents = super().write(persona=persona, persona_text=persona_text, events_text=events_text)
        if len(self.written) == 4:
            self._everyone_left.set()
        return contents


class _BreaksInBackground(ScriptedEpisodeWriter):
    def __init__(self, started: threading.Event, release: threading.Event) -> None:
        super().__init__()
        self._started = started
        self._release = release

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        if _is_background():
            self._started.set()
            self._release.wait(5)
            raise KeyError("a bug in our code")
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class _FinishesInBackgroundWhenReleased(ScriptedEpisodeWriter):
    def __init__(self, started: threading.Event, release: threading.Event) -> None:
        super().__init__()
        self._started = started
        self._release = release

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        if _is_background():
            self._started.set()
            self._release.wait(5)
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class _SlowInBackground(ScriptedEpisodeWriter):
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        if _is_background():
            time.sleep(0.2)
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class _ChoosingBreaksWhileWriting(MurmuringActionChoosing):
    """裏で書き起こしている途中で呼ばれたら、書き起こしを進ませてから、行動選びも不具合で落ちる。"""

    def __init__(self, started: threading.Event, release: threading.Event) -> None:
        super().__init__()
        self._started = started
        self._release = release

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self._started.is_set():
            self._release.set()
            raise ZeroDivisionError("another bug")
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


class TestPlayStopsOnMemoryWritingDefect:
    """新しい世界の遊びが、裏の書き起こしで起きたこちらのコードの不具合を数えて続けずに止まり、続きから回せない形で終わることを保証する (#2563)。"""

    def test_failing_to_put_episodes_into_memory_stops_the_play(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """裏で書いたエピソードを記憶に入れる所が例外を投げると、決めた 30 巡りまで進まずに MemoryWritingDefect で止まり、元の例外が原因に付き、どのハンドラのどの段かが文に入る。"""

        def broken(self: WriteEpisodesHandler, result: AddEpisodesToMemoryCommand) -> None:
            raise KeyError("a bug in our code")

        monkeypatch.setattr(WriteEpisodesHandler, "apply", broken)
        choosing = MurmuringActionChoosing()

        with pytest.raises(
            MemoryWritingDefect,
            match=r"WriteEpisodesHandler application_failed \(ShortTermMemoryRangeFilledEvent\): KeyError: 'a bug",
        ) as stopped:
            _play(tmp_path, round_limit=30, choosing=choosing).play()

        assert isinstance(stopped.value.__cause__, KeyError)
        assert _stopped_as(tmp_path) is None

    @pytest.mark.parametrize(
        "stop_at_round_limit", [STOP_AT_ROUND_LIMIT_BY_ENDING, STOP_AT_ROUND_LIMIT_BY_INTERRUPTING]
    )
    def test_defect_found_only_at_the_very_end_leaves_a_run_that_is_not_resumed(
        self, tmp_path: Path, stop_at_round_limit: str
    ) -> None:
        """不具合が、全員が離れたあと (終わり) か巡りの上限のあと (中断) に書き起こしを止めるときに初めて見つかっても、遊びは止まり、止め方の印は残らず、続きから回そうとすると断られる。"""
        if stop_at_round_limit == STOP_AT_ROUND_LIMIT_BY_ENDING:
            writer: EpisodeWriter = _BreaksInBackgroundAfterEveryoneLeft()
            wait_limit = 0.2
        else:
            released = threading.Event()
            released.set()
            writer = _BreaksInBackground(threading.Event(), released)
            wait_limit = 5.0
        play = _play(
            tmp_path,
            round_limit=2,
            episode_writer=writer,
            wait_limit_seconds=wait_limit,
            stop_at_round_limit=stop_at_round_limit,
        )

        with pytest.raises(MemoryWritingDefect, match="KeyError"):
            play.play()

        assert _stopped_as(tmp_path) is None
        with pytest.raises(ResumeRefusedError, match="was not stopped"):
            _play(tmp_path, round_limit=1, resuming=True)

    def test_another_error_is_not_hidden_by_the_defect_and_the_defect_is_logged(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """行動選びの不具合で止まる途中に、裏の書き起こしの不具合も見つかると、外に出るのは行動選びの例外のまま、書き起こしの不具合は元の例外つきで error ログに残り、保存先は 2 つとも閉じている。"""
        started, release = threading.Event(), threading.Event()
        play = _play(
            tmp_path,
            round_limit=10,
            episode_writer=_BreaksInBackground(started, release),
            choosing=_ChoosingBreaksWhileWriting(started, release),
        )

        with caplog.at_level(logging.ERROR), pytest.raises(ZeroDivisionError, match="another bug"):
            play.play()

        logged = [r for r in caplog.records if "WriteEpisodesHandler handler_failed" in r.getMessage()]
        assert logged and all(r.exc_info and r.exc_info[0] is KeyError for r in logged)
        assert _stopped_as(tmp_path) is None
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            play.now()
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            play._beings_store.checkpoint()

    def test_writing_finished_while_stopping_on_another_error_is_kept(self, tmp_path: Path) -> None:
        """行動選びの不具合で止まる途中に書き終わったエピソードは、捨てずに beings.sqlite に残る。落ちた run を調べる材料になる。"""
        started, release = threading.Event(), threading.Event()
        play = _play(
            tmp_path,
            round_limit=10,
            episode_writer=_FinishesInBackgroundWhenReleased(started, release),
            choosing=_ChoosingBreaksWhileWriting(started, release),
        )

        with pytest.raises(ZeroDivisionError, match="another bug"):
            play.play()

        assert any(_episodes(tmp_path))


class TestInterruptedPlayKeepsLateWriting:
    """中断で止めるとき、書きかけの書き起こしを待って記憶に入れてから止め、続きから回した遊びに引き継ぐことを保証する (#2563)。"""

    def test_episode_finished_while_stopping_is_kept_by_the_resumed_play(self, tmp_path: Path) -> None:
        """2 巡り目の終わりに埋まった範囲を裏で書いている途中で中断すると、書き終わった 1 件ずつが 4 人の記憶に入って止まり、続きから 1 巡り回して離れたあとも、その 1 件は同じ ID で残り、同じ出来事は二度書かれない。"""
        interrupted = _play(
            tmp_path,
            round_limit=2,
            episode_writer=_SlowInBackground(),
            stop_at_round_limit=STOP_AT_ROUND_LIMIT_BY_INTERRUPTING,
        ).play()
        kept = _episodes(tmp_path)

        assert (interrupted.writing_failures, _stopped_as(tmp_path)) == ({}, "INTERRUPTED")
        assert [len(episodes) for episodes in kept] == [1, 1, 1, 1]

        resumed = _play(tmp_path, round_limit=1, resuming=True).play()

        assert resumed.writing_failures == {}
        for before, after in zip(kept, _episodes(tmp_path), strict=True):
            assert before[0].episode_id in {episode.episode_id for episode in after}
            lines = [line for e in after for line in e.body.splitlines() if line.startswith("- [")]
            assert len(after) >= 2 and len(lines) == len(set(lines))
