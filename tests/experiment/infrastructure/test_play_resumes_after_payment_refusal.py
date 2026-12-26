"""支払いを理由に呼び出しを断られた run が、断られた人の手番を残し、世界を進めずに止まり、別の OUT で開き直して、その手番から続くことを、本物の run の配線で保証する (D2761)。"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingRefusedForPayment,
    ActionChoosingReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.game_world_run import run_summary
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.play_rounds import ChoosingRefusedForPayment, PlayStopped
from ai_rpg_world.play_session.domain.turn_rounds import RoundLimitReached, RoundsStoppedAs

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_REFUSED = "LlmApiCallException: LLM API call failed: litellm.APIError: 402 in_flight_budget_exhausted"
_FILES = ("world.sqlite", "beings.sqlite")
_NAMED = re.compile(r"あなたは(.+?)、")


class _RefusingGen(ActionChoosingCompletion):
    """決めた回数だけつぶやき、そのあとはゲンの呼び出しだけを、支払いを理由に断る。ほかの人はつぶやき続ける。"""

    def __init__(self, *, after_calls: int) -> None:
        self._left = after_calls
        self._lock = threading.Lock()
        self._murmuring = MurmuringActionChoosing()
        self.asked: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        found = _NAMED.search(messages[0]["content"])
        assert found is not None
        with self._lock:
            self.asked.append(found.group(1))
            self._left -= 1
            refuses = self._left < 0 and found.group(1) == "ゲン"
        if refuses:
            raise ActionChoosingRefusedForPayment(_REFUSED)
        return self._murmuring.choose_action(messages, tools, reasoning_off=reasoning_off)


class _AskedNames(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._murmuring = MurmuringActionChoosing()
        self.asked: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        found = _NAMED.search(messages[0]["content"])
        assert found is not None
        with self._lock:
            self.asked.append(found.group(1))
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


def _rounds(folder: Path) -> dict[str, Any]:
    with sqlite3.connect(folder / "world.sqlite") as world:
        (state,) = world.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    rounds: dict[str, Any] = json.loads(state)
    return rounds


def _versions(folder: Path) -> tuple[int, int]:
    with sqlite3.connect(folder / "world.sqlite") as world:
        (storage,) = world.execute("SELECT storage_version FROM play_storage").fetchone()
        (rounds,) = world.execute("SELECT version FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    return int(storage), int(rounds)


def _without_round_limit(rounds: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in rounds.items() if key != "round_limit"}


def _checkpoint(folder: Path) -> str:
    with sqlite3.connect(folder / "beings.sqlite") as beings:
        (checkpoint,) = beings.execute("SELECT checkpoint FROM being_storage").fetchone()
    return str(checkpoint)


@pytest.mark.parametrize("at_once", [True, False], ids=["at_once", "one_by_one"])
class TestStoppingOnPaymentRefusal:
    """廃坑の山村で 1 巡り動いたあと、2 巡り目でゲンだけが支払いを理由に断られた run を見る。"""

    def test_stops_in_the_round_without_moving_the_world(self, tmp_path: Path, at_once: bool) -> None:
        """2 巡り目でゲンが断られると、ほかの 3 人は手を打ち、巡りを開いたまま、時間を進めずに中断になる。run の結果に理由が残る。"""
        result = _mine(tmp_path, _RefusingGen(after_calls=4), round_limit=10, at_once=at_once).play()

        assert result.stopped == PlayStopped(ChoosingRefusedForPayment((_REFUSED,)))
        assert (result.stopped_as, result.left_environment) == (RoundsStoppedAs.INTERRUPTED, ())
        assert (result.last_tick.value, result.finished_turns) == (1, 7)
        rounds = _rounds(tmp_path)
        assert (rounds["closed_rounds"], rounds["stopped_as"]) == (1, "INTERRUPTED")
        assert rounds["open_round"]["number"] == 2
        assert set(rounds["open_round"]["due"]) - set(rounds["open_round"]["finished"]) == {"gen"}
        summary = run_summary(result)
        assert (summary["outcome"], summary["stop_reasons"], summary["failed_choices"]) == (
            "CHOOSING_REFUSED_FOR_PAYMENT",
            [_REFUSED],
            [],
        )

    def test_saved_rounds_keep_the_same_shape(self, tmp_path: Path, at_once: bool) -> None:
        """巡りを開いたまま止めた保存も、巡りの切れ目で止めた保存と同じ鍵と版の形で書かれ、巡りの中の鍵も前からある 3 つだけ。"""
        refused, between = tmp_path / "refused", tmp_path / "between"
        refused.mkdir()
        between.mkdir()
        _mine(refused, _RefusingGen(after_calls=4), round_limit=10, at_once=at_once).play()
        _mine(between, MurmuringActionChoosing(), round_limit=1, at_once=at_once).play()

        assert _rounds(refused).keys() == _rounds(between).keys()
        assert _versions(refused) == _versions(between)
        assert set(_rounds(refused)["open_round"]) == {"number", "due", "finished"}

    def test_resumed_run_starts_with_the_refused_turn(self, tmp_path: Path, at_once: bool) -> None:
        """別の OUT に写して開き直すと、最初はゲンだけに頼み、その巡りを閉じてから 4 人に頼み、上限で終わる。世界と Being の閉じた巡りの数が合う。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        first.mkdir()
        _mine(first, _RefusingGen(after_calls=4), round_limit=10, at_once=at_once).play()
        choosing = _AskedNames()

        result = _mine(_copied(first, resumed), choosing, round_limit=2, at_once=at_once, resuming=True).play()

        assert result.stopped == PlayStopped(RoundLimitReached())
        assert choosing.asked[0] == "ゲン"
        assert sorted(choosing.asked[1:]) == sorted(["ハル", "ミオ", "ゲン", "サヨ"])
        assert (result.closed_rounds_at_start, result.last_tick.value, result.finished_turns) == (1, 3, 5)
        assert _checkpoint(resumed) == "3"

    def test_refused_again_after_resuming_stops_at_once_without_changing_the_round(
        self, tmp_path: Path, at_once: bool
    ) -> None:
        """開き直してもゲンがまた断られると、ゲンだけに頼んで時間を進めずにすぐ止まり、2 回繰り返しても巡りの中身は、続けた分だけ延びる上限のほかは変わらない。"""
        first = tmp_path / "first"
        first.mkdir()
        _mine(first, _RefusingGen(after_calls=4), round_limit=10, at_once=at_once).play()
        rounds_before = _rounds(first)

        previous = first
        for again in ("again_1", "again_2"):
            choosing = _RefusingGen(after_calls=0)
            result = _mine(
                _copied(previous, tmp_path / again), choosing, round_limit=10, at_once=at_once, resuming=True
            ).play()
            assert (result.stopped, choosing.asked) == (PlayStopped(ChoosingRefusedForPayment((_REFUSED,))), ["ゲン"])
            assert (result.last_tick.value, result.finished_turns) == (1, 0)
            assert _without_round_limit(_rounds(tmp_path / again)) == _without_round_limit(rounds_before)
            assert _checkpoint(tmp_path / again) == "1"
            previous = tmp_path / again
