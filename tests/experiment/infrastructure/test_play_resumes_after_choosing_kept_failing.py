"""選べない失敗が続いて止まった run を巡りの切れ目から続けられ、世界が終わった run は入り直す前に断ることを、本物の run の配線で保証する (#2433)。"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingCompletion,
    ActionChoosingReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DeliveryChannel, DeliveryGuarantee
from ai_rpg_world.experiment.infrastructure.game_world_play import (
    GameWorldPlay,
    GameWorldPlayResult,
    GameWorldWriters,
    ResumeRefusedError,
)
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.play_rounds import PlayStopped, WorldEnded
from ai_rpg_world.play_session.domain.turn_rounds import (
    ChoiceFailed,
    ChoosingKeptFailing,
    RoundLimitReached,
    RoundsStoppedAs,
    TurnFinishedEvent,
)
from tests.experiment.infrastructure.station_drill_near_the_end import (
    ENDING,
    PEOPLE,
    finish_the_last_task,
    is_mori,
    memories,
    raise_task_flags,
    speak,
    station_drill_one_step_before_the_end,
)

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_DOWN = "ServiceUnavailable: provider is down"
_FILES = ("world.sqlite", "beings.sqlite")


class _ProviderGoesDown(ActionChoosingCompletion):
    """決めた回数だけつぶやき、そのあとは提供元が落ちて、呼び出しがすべて失敗する。"""

    def __init__(self, *, after_calls: int) -> None:
        self._left = after_calls
        self._lock = threading.Lock()
        self._murmuring = MurmuringActionChoosing()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._left -= 1
            is_down = self._left < 0
        if is_down:
            raise ActionChoosingCallFailed(_DOWN)
        return self._murmuring.choose_action(messages, tools, reasoning_off=reasoning_off)


def _mine(
    folder: Path, choosing: ActionChoosingCompletion, *, round_limit: int, at_once: bool, resuming: bool = False
) -> GameWorldPlay:
    return GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=round_limit,
        world_path=folder / "world.sqlite",
        beings_path=folder / "beings.sqlite",
        turns_at_once=at_once,
        resuming=resuming,
    )


def _copied(stopped: Path, to: Path) -> Path:
    to.mkdir()
    for file in _FILES:
        shutil.copyfile(stopped / file, to / file)
    return to


def _contents(folder: Path) -> list[list[str]]:
    contents = []
    for file in _FILES:
        with sqlite3.connect(folder / file) as connection:
            contents.append(list(connection.iterdump()))
    return contents


def _rounds(folder: Path) -> dict[str, Any]:
    with sqlite3.connect(folder / "world.sqlite") as world:
        (state,) = world.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    rounds: dict[str, Any] = json.loads(state)
    return rounds


def _short_term_memories(folder: Path) -> dict[str, dict[str, Any]]:
    with sqlite3.connect(folder / "beings.sqlite") as beings:
        return {
            being_id: json.loads(state)
            for being_id, state in beings.execute(
                "SELECT being_id, state FROM being_state WHERE kind = 'short_term_memory'"
            )
        }


@pytest.mark.parametrize("at_once", [True, False], ids=["at_once", "one_by_one"])
class TestResumingAfterTheProviderWentDown:
    """廃坑の山村で 1 巡り動いたあと提供元が落ち、4 人とも 2 巡り続けて選べずに止まった run が、巡りの切れ目から続くことを保証する。"""

    def test_stops_at_the_end_of_the_round_without_leaving_the_environment(self, tmp_path: Path, at_once: bool) -> None:
        """失敗の連続で止まると、3 つ目の巡りを閉じ、時間を進めてから中断になる。誰も環境を離れず、止めた理由は上限での中断と見分けられる。"""
        result = _mine(tmp_path, _ProviderGoesDown(after_calls=4), round_limit=10, at_once=at_once).play()

        assert result.stopped == PlayStopped(ChoosingKeptFailing((_DOWN,) * 8))
        assert (result.stopped_as, result.left_environment) == (RoundsStoppedAs.INTERRUPTED, ())
        assert (result.last_tick.value, result.finished_turns) == (3, 12)
        rounds = _rounds(tmp_path)
        assert (rounds["closed_rounds"], rounds["open_round"], rounds["stopped_as"]) == (3, None, "INTERRUPTED")

    def test_resumed_run_goes_on_from_the_next_round_with_the_memories_it_had(
        self, tmp_path: Path, at_once: bool
    ) -> None:
        """別の OUT に写し、提供元を替えて 3 巡り続けると、4 つ目の巡りから 4 人とも毎巡り手を打って上限で終わる。止まる前の記憶は残り、世界と Being の閉じた巡りの数が合う。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        _mine(first, _ProviderGoesDown(after_calls=4), round_limit=10, at_once=at_once).play()
        before = _contents(first)

        play = _mine(_copied(first, resumed), MurmuringActionChoosing(), round_limit=3, at_once=at_once, resuming=True)
        result = play.play()

        assert result.stopped == PlayStopped(RoundLimitReached())
        assert (result.closed_rounds_at_start, result.last_tick.value, result.finished_turns) == (3, 6, 12)
        with sqlite3.connect(resumed / "beings.sqlite") as beings:
            assert beings.execute("SELECT checkpoint FROM being_storage").fetchone() == ("6",)
        remembered_before = _short_term_memories(first)
        for being_id, memory in _short_term_memories(resumed).items():
            earlier = remembered_before[being_id]["experiences"]
            assert earlier
            assert memory["experiences"][: len(earlier)] == earlier
            assert len(memory["experiences"]) > len(earlier)
        assert _contents(first) == before

    def test_resumed_run_stops_again_when_choosing_keeps_failing_again(self, tmp_path: Path, at_once: bool) -> None:
        """提供元が落ちたまま続けると、すぐには止まらず、数え直した 8 件目のある 5 つ目の巡りを閉じて、また中断になる。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        _mine(first, _ProviderGoesDown(after_calls=4), round_limit=10, at_once=at_once).play()

        result = _mine(
            _copied(first, resumed), _ProviderGoesDown(after_calls=0), round_limit=10, at_once=at_once, resuming=True
        ).play()

        assert result.stopped == PlayStopped(ChoosingKeptFailing((_DOWN,) * 8))
        assert (result.stopped_as, result.finished_turns) == (RoundsStoppedAs.INTERRUPTED, 8)
        assert _rounds(resumed)["closed_rounds"] == 5


class _OnePersonFailsFirstInTheSecondRound(ActionChoosingCompletion):
    """1 巡り目は 8 人とも失敗する。2 巡り目はモリ以外の 1 人が先に失敗し、そのターンが終わってから、残りの人の返事が返る。"""

    def __init__(self, *, mori_finishes_the_last_task: bool) -> None:
        self._mori_finishes = mori_finishes_the_last_task
        self._calls = 0
        self._first_failed = False
        self._lock = threading.Lock()
        self.first_failure_counted = threading.Event()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._calls += 1
            fails = self._calls <= PEOPLE
            if not fails and not self._first_failed and not is_mori(messages):
                self._first_failed = fails = True
        if fails:
            raise ActionChoosingCallFailed(_DOWN)
        assert self.first_failure_counted.wait(10), "nobody failed in the second round"
        if self._mori_finishes:
            if is_mori(messages):
                return finish_the_last_task()
        return speak("つながった")


def _on_finished_turns(play: GameWorldPlay, handle: Any) -> None:
    play._turn_round_dispatcher.register_after_commit(
        TurnFinishedEvent, handle, channel=DeliveryChannel.OBSERVATION, guarantee=DeliveryGuarantee.DURABLE_RETRY
    )


def _played_station(folder: Path, choosing: _OnePersonFailsFirstInTheSecondRound) -> Any:
    play = station_drill_one_step_before_the_end(folder, choosing, ScriptedEpisodeWriter())

    def counted(event: TurnFinishedEvent) -> None:
        if event.round == 2 and isinstance(event.outcome, ChoiceFailed):
            choosing.first_failure_counted.set()

    _on_finished_turns(play, counted)
    return play.play()


def _station_ended_by_the_passing_of_time(tmp_path: Path) -> GameWorldPlayResult:
    play = station_drill_one_step_before_the_end(tmp_path, _ProviderGoesDown(after_calls=0), ScriptedEpisodeWriter())

    def last_task_is_done(event: TurnFinishedEvent) -> None:
        if (event.round, event.order) == (2, PEOPLE):
            play._scope.run(
                lambda session: raise_task_flags(play._start_command.open_world.design, session, ("weather",))
            )

    _on_finished_turns(play, last_task_is_done)

    return play.play()


class TestTheRoundWhereChoosingKeptFailing:
    """失敗の連続で止めると決まった巡りでも、残りの人は最後まで選び、そのあいだの世界の終わりが優先されることを、観測所の点検で保証する。"""

    def test_people_who_can_still_choose_act_before_the_play_stops(self, tmp_path: Path) -> None:
        """2 巡り目の 1 人目の失敗で止めると決まっても、残りの 7 人は手を打ち、その巡りを閉じてから止まる。"""
        result = _played_station(tmp_path, _OnePersonFailsFirstInTheSecondRound(mori_finishes_the_last_task=False))

        assert isinstance(result.stopped.reason, ChoosingKeptFailing)
        assert result.stopped.discarded == ()
        assert (result.finished_turns, result.last_tick.value) == (PEOPLE * 2, 2)
        assert all(any("つながった" in text for text in texts) for texts, _ in memories(tmp_path).values())

    def test_world_ended_by_a_remaining_person_stops_as_the_world_ending(self, tmp_path: Path) -> None:
        """止めると決まった巡りでモリが最後の点検を終えると、世界の終わりとして止まり、8 人とも結末を 1 回ずつ覚えて環境を離れる。"""
        result = _played_station(tmp_path, _OnePersonFailsFirstInTheSecondRound(mori_finishes_the_last_task=True))

        assert result.stopped.reason == WorldEnded()
        assert result.stopped_as is RoundsStoppedAs.ENDED
        assert len(result.left_environment) == PEOPLE
        assert [sum(ENDING in text for text in texts) for texts, _ in memories(tmp_path).values()] == [1] * PEOPLE

    def test_world_ended_by_the_passing_of_time_stops_as_the_world_ending(self, tmp_path: Path) -> None:
        """2 巡りとも全員が選べずに止めると決まっても、そのあと時間を進めて世界が終わると、世界の終わりとして止まり、全員が環境を離れる。"""
        result = _station_ended_by_the_passing_of_time(tmp_path)

        assert result.stopped == PlayStopped(WorldEnded())
        assert (result.stopped_as, result.last_tick.value) == (RoundsStoppedAs.ENDED, 2)
        assert len(result.left_environment) == PEOPLE


class TestRunsThatCannotBeResumed:
    """続きから回せない run を、何も変える前に、本当の理由を出して断ることを保証する。"""

    def test_run_whose_world_ended_is_refused_before_anyone_enters_again(self, tmp_path: Path) -> None:
        """モリが最後の点検を終えて世界が終わった run を続きから回そうとすると、世界が終わっていると断り、2 つのファイルの中身は変わらない。"""
        _played_station(tmp_path, _OnePersonFailsFirstInTheSecondRound(mori_finishes_the_last_task=True))
        before = _contents(tmp_path)

        with pytest.raises(ResumeRefusedError, match="the world has ended"):
            station_drill_one_step_before_the_end(
                tmp_path, MurmuringActionChoosing(), ScriptedEpisodeWriter(), resuming=True
            )

        assert _contents(tmp_path) == before

    def test_run_whose_world_ended_after_its_last_round_closed_is_refused(self, tmp_path: Path) -> None:
        """巡りを閉じたあと、時間を進めて世界が終わった run も、続きから回そうとすると、世界が終わっていると断り、2 つのファイルの中身は変わらない。"""
        _station_ended_by_the_passing_of_time(tmp_path)
        assert _rounds(tmp_path)["open_round"] is None
        before = _contents(tmp_path)

        with pytest.raises(ResumeRefusedError, match="the world has ended"):
            station_drill_one_step_before_the_end(
                tmp_path, MurmuringActionChoosing(), ScriptedEpisodeWriter(), resuming=True
            )

        assert _contents(tmp_path) == before

    def test_run_stopped_with_a_round_left_open_is_refused(self, tmp_path: Path) -> None:
        """巡りを開いたまま終わりで止まった古い保存は、どの巡りが開いたままかを出して断り、2 つのファイルの中身は変わらない。"""
        _mine(tmp_path, _ProviderGoesDown(after_calls=4), round_limit=10, at_once=True).play()
        rounds = _rounds(tmp_path)
        old = {
            **rounds,
            "open_round": {"number": rounds["closed_rounds"] + 1, "due": ["gen"], "finished": ["gen"]},
            "stopped_as": "ENDED",
        }
        with sqlite3.connect(tmp_path / "world.sqlite") as world:
            world.execute(
                "UPDATE play_state SET state = ? WHERE kind = 'turn_rounds'",
                (json.dumps(old, ensure_ascii=False, sort_keys=True),),
            )
        before = _contents(tmp_path)

        with pytest.raises(ResumeRefusedError, match="stopped in the middle of round 4"):
            _mine(tmp_path, MurmuringActionChoosing(), round_limit=3, at_once=True, resuming=True)

        assert _contents(tmp_path) == before
