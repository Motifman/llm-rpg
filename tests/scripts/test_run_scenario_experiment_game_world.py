from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from scripts import run_scenario_experiment  # noqa: E402
from scripts.run_scenario_experiment import main  # noqa: E402

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession  # noqa: E402
from ai_rpg_world.being.application.choose_action import ActionChoosingReply  # noqa: E402
from ai_rpg_world.being.application.handlers.write_episodes_handler import WriteEpisodesHandler  # noqa: E402
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingDefect  # noqa: E402
from ai_rpg_world.being.domain import short_term_memory  # noqa: E402
from ai_rpg_world.being.domain.backstory_writer import (  # noqa: E402
    BackstoryWritingGotNoUsableReply,
    WrittenBackstory,
)
from ai_rpg_world.being.domain.being_id import BeingId  # noqa: E402
from ai_rpg_world.being.domain.episode_writer import EpisodeContents, EpisodeWritingGotNoUsableReply  # noqa: E402
from ai_rpg_world.being.domain.persona import Persona  # noqa: E402
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore  # noqa: E402
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter  # noqa: E402
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter  # noqa: E402
from ai_rpg_world.experiment.infrastructure import game_world_run  # noqa: E402
from ai_rpg_world.experiment.infrastructure.game_world_play import (  # noqa: E402
    AuxCallsForwarded,
    GameWorldPlayResult,
    GameWorldWriters,
)
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall, AuxLlmComponent  # noqa: E402
from ai_rpg_world.experiment.infrastructure.llm_call_capture import current_label  # noqa: E402
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing  # noqa: E402
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId, WorldTick  # noqa: E402
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import (  # noqa: E402
    STORAGE_VERSION,
    connect_world_file,
)
from ai_rpg_world.play_session.application.play_rounds import DiscardedChoice, PlayStopped, WorldEnded  # noqa: E402
from ai_rpg_world.play_session.application.play_state_store import PlayScope  # noqa: E402
from ai_rpg_world.play_session.domain.turn_rounds import ChoosingKeptFailing, RoundLimitReached  # noqa: E402
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import (  # noqa: E402
    SqlitePlayStateStore,
)

_SCENARIOS = _REPO_ROOT / "data" / "scenarios"
_MINE_VILLAGE_V2 = _SCENARIOS / "mine_village_v2.yaml"


def _run_end(out: Path) -> dict[str, object]:
    [end] = [e for e in map(json.loads, (out / "trace.jsonl").read_text().splitlines()) if e["kind"] == "run_end"]
    return end["payload"]


def _without_day_night(tmp_path: Path) -> Path:
    shutil.copytree(_SCENARIOS / "common", tmp_path / "common")
    text = _MINE_VILLAGE_V2.read_text(encoding="utf-8")
    start = text.index("  day_night:\n")
    end = start + 5 + re.search(r"\n  [a-z_]+:", text[start + 5 :]).start() + 1  # type: ignore[union-attr]
    scenario = tmp_path / "mine_village_without_day_night.yaml"
    scenario.write_text(text[:start] + "  day_night: null\n" + text[end:], encoding="utf-8")
    return scenario


def _stored_rounds(out: Path) -> dict[str, object]:
    with sqlite3.connect(out / "world.sqlite") as connection:
        (state,) = connection.execute("SELECT state FROM play_state WHERE kind = 'turn_rounds'").fetchone()
    return json.loads(state)  # type: ignore[no-any-return]


def _beings_checkpoint(out: Path) -> str | None:
    with sqlite3.connect(out / "beings.sqlite") as connection:
        return connection.execute("SELECT checkpoint FROM being_storage").fetchone()[0]  # type: ignore[no-any-return]


def _world_random_state(out: Path) -> str | None:
    with sqlite3.connect(out / "world.sqlite") as connection:
        return connection.execute("SELECT random_state FROM world").fetchone()[0]  # type: ignore[no-any-return]


def _profile(tmp_path: Path, **overrides: object) -> Path:
    profile = json.loads((_REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json").read_text())
    profile.update(overrides)
    path = tmp_path / "experiment.json"
    path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
    return path


class TestGameWorldSmokeRun:
    """run の入口が、profile の world に game_world と書かれたとき、新しい世界で廃坑の山村 v2 を回すことを保証する。"""

    def test_smoke_profile_plays_the_mine_village_to_the_round_limit(self, tmp_path: Path) -> None:
        """smoke_stub_game_world で 3 tick 回すと、4 人が毎巡りターンを終え (12 ターン)、決めた巡りの数で止まったと run_end に残り、LLM の呼び出し 12 行が prompt_dataset に残る。"""
        out = tmp_path / "run"

        code = main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert code == 0
        end = _run_end(out)
        assert (end["outcome"], end["last_tick"], end["finished_turns"]) == ("ROUND_LIMIT_REACHED", 3, 12)
        assert end["memory_writing_failures"] == {}
        assert (end["llm_calls_recorded"], end["llm_calls_not_recorded"]) == (12, 0)
        assert (end["choice_results_recorded"], end["choice_results_not_recorded"]) == (12, 0)
        assert "choice results written to prompt_dataset: 12 (not written: 0)" in (out / "report.md").read_text()
        assert (end["choices_resent_without_thinking"], end["resent_choices_still_without_a_move"]) == (0, 0)
        assert (
            "choices resent without thinking after being cut off while thinking: 0 (still without a move: 0)"
            in (out / "report.md").read_text()
        )
        assert len((out / "prompt_dataset" / "calls.jsonl").read_text().splitlines()) == 12
        assert (out / "report.md").exists()

    def test_resolved_config_marks_the_game_world_and_the_scenario_hash(self, tmp_path: Path) -> None:
        """experiment.config.resolved.json に、新しい世界で動いた印 (world=game_world) とシナリオの sha256 が残る。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out), "--max-world-ticks", "1"])

        resolved = json.loads((out / "experiment.config.resolved.json").read_text())
        assert resolved["world"] == "game_world"
        assert resolved["scenario_sha256"] == hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest()
        assert resolved["runtime_config"]["wake_waiting_after_rounds"] == 3

    def test_scenario_without_day_and_night_plays_to_the_round_limit(self, tmp_path: Path) -> None:
        """昼夜を宣言していない廃坑の山村を smoke_stub_game_world で 3 tick 回すと、入口で止まらずに 4 人が毎巡りターンを終え (12 ターン)、決めた巡りの数で止まったと run_end に残る (#2473)。"""
        out = tmp_path / "run"

        code = main(
            ["--profile", "smoke_stub_game_world", "--scenario", str(_without_day_night(tmp_path)), "--out", str(out)]
        )

        assert code == 0
        end = _run_end(out)
        assert (end["outcome"], end["last_tick"], end["finished_turns"]) == ("ROUND_LIMIT_REACHED", 3, 12)


class TestGameWorldStopsAtTheEntrance:
    """run の入口が、新しい世界で回せない条件を、世界を開く前に止めて知らせることを保証する。"""

    def test_key_the_game_world_does_not_read_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """古い世界の鍵 (LLM_IDLE_TIMEOUT_TICKS) を runtime_config に書くと、効かない設定として断り、run を始めない。"""
        profile = _profile(tmp_path, runtime_config={"LLM_CLIENT": "stub", "LLM_IDLE_TIMEOUT_TICKS": 6})

        with pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(profile), "--out", str(tmp_path / "run")])

        assert stopped.value.code == 2
        assert "LLM_IDLE_TIMEOUT_TICKS" in capsys.readouterr().err

    @pytest.mark.parametrize("written", [True, False])
    def test_snapshot_save_is_refused_as_a_removed_field(
        self, written: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """外した欄 snapshot_save を書くと、真でも偽でも、黙って無視せずに断る。"""
        profile = _profile(tmp_path, snapshot_save=written)

        with pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(profile), "--out", str(tmp_path / "run")])

        assert stopped.value.code == 2
        assert "snapshot_save" in capsys.readouterr().err

    def test_unknown_world_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """world に知らない名前を書くと、run を始めずに断る。"""
        profile = _profile(tmp_path, world="game_wrold")

        with pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(profile), "--out", str(tmp_path / "run")])

        assert stopped.value.code == 2
        assert "unknown world" in capsys.readouterr().err

    @pytest.mark.parametrize("written", [{}, {"world": "world_graph"}])
    def test_old_world_profile_is_refused_and_says_what_to_write(
        self, written: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """world の無い設定と world_graph の設定は、古い世界のものでもう回せないと知らせ、何を書けばよいかを添えて断る。OUT は作らない。"""
        profile = tmp_path / "old.json"
        profile.write_text(json.dumps({"scenario": str(_MINE_VILLAGE_V2), **written}), encoding="utf-8")

        with pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(profile), "--out", str(tmp_path / "run")])

        assert stopped.value.code == 2
        message = capsys.readouterr().err
        assert "古い世界はもう回せません" in message and '"world": "game_world"' in message
        assert not (tmp_path / "run").exists()

    @pytest.mark.parametrize("mode", ["resume", "replay"])
    def test_replaying_from_a_snapshot_is_refused(
        self, mode: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """外した欄 snapshot_load_mode を書くと、値に関わらず、黙って無視せずに断る。"""
        profile = _profile(tmp_path, snapshot_load_mode=mode)

        with pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(profile), "--out", str(tmp_path / "run")])

        assert stopped.value.code == 2
        assert "snapshot_load_mode" in capsys.readouterr().err

    def test_round_limit_below_one_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """--max-world-ticks 0 を渡すと、巡りの上限が 1 以上でないと知らせて断る。"""
        with pytest.raises(SystemExit) as stopped:
            main(["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "run"), "--max-world-ticks", "0"])

        assert stopped.value.code == 2
        assert "max_world_ticks must be >= 1" in capsys.readouterr().err


class _PlayStoppingWith:
    def __init__(
        self,
        stopped: PlayStopped | Exception,
        refused_handlers: dict[tuple[str, str], int] | None = None,
        *,
        refused_actions: dict[tuple[str, str], int] | None = None,
        misfit_choices: dict[str, int] | None = None,
    ) -> None:
        self._stopped = stopped
        self._refused_handlers = refused_handlers or {}
        self._refused_actions = refused_actions or {}
        self._misfit_choices = misfit_choices or {}

    def forward_aux_calls(self, forward: object) -> None:
        pass

    def play(self, **_: object) -> GameWorldPlayResult:
        if isinstance(self._stopped, Exception):
            raise self._stopped
        return GameWorldPlayResult(
            stopped=self._stopped,
            last_tick=WorldTick(4),
            finished_turns=9,
            failed_choices=(),
            writing_failures={},
            refused_handlers=self._refused_handlers,
            refused_actions=self._refused_actions,
            misfit_choices=self._misfit_choices,
        )


class TestGameWorldRunResult:
    """run の入口が、遊びの止まり方を終了コードと run_end に写すことを保証する。"""

    def test_play_that_kept_failing_to_choose_exits_with_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """選び続けて失敗して止まった遊びは、終了コード 1 になり、run_end に止まった理由の並びが残る。"""
        stopped = PlayStopped(ChoosingKeptFailing(reasons=("TimeoutError: a",) * 8))
        monkeypatch.setattr(run_scenario_experiment, "prepare_game_world_play", lambda **_: _PlayStoppingWith(stopped))
        out = tmp_path / "run"

        code = main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert code == 1
        end = _run_end(out)
        assert (end["outcome"], end["stop_reasons"]) == ("CHOOSING_KEPT_FAILING", ["TimeoutError: a"] * 8)

    def test_play_that_raised_leaves_a_run_end_with_the_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """遊びの途中で例外が出ると、その例外を上に出し、trace には outcome=ERROR の run_end が残る。"""
        monkeypatch.setattr(
            run_scenario_experiment,
            "prepare_game_world_play",
            lambda **_: _PlayStoppingWith(RuntimeError("store broke")),
        )
        out = tmp_path / "run"

        with pytest.raises(RuntimeError, match="store broke"):
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert end["outcome"] == "ERROR" and "store broke" in str(end["error"])

    @pytest.mark.parametrize(
        ("stopped", "expected"),
        [
            (
                PlayStopped(WorldEnded(), (DiscardedChoice(person=PersonId("mio"), exchange=None, failure=None),)),
                ("WORLD_ENDED", None, 1),
            ),
            (PlayStopped(RoundLimitReached()), ("ROUND_LIMIT_REACHED", None, 0)),
            (
                PlayStopped(ChoosingKeptFailing(reasons=("TimeoutError: a",) * 8)),
                ("CHOOSING_KEPT_FAILING", ["TimeoutError: a"] * 8, 0),
            ),
        ],
    )
    def test_run_end_names_how_the_play_stopped(
        self,
        stopped: PlayStopped,
        expected: tuple[str, list[str] | None, int],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """世界の終わり・巡りの上限・選び続けた失敗のどれで止まっても、run_end の outcome・stop_reasons・捨てた選択の数が止まった結果どおりに残る。"""
        monkeypatch.setattr(run_scenario_experiment, "prepare_game_world_play", lambda **_: _PlayStoppingWith(stopped))
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert (end["outcome"], end["stop_reasons"], end["discarded_choices"]) == expected


class TestRefusedHandlersInTheRunRecord:
    """run の入口が、世界に断られたハンドラの数を、run_end と report.md にハンドラの名前と error_code ごとに残すことを保証する。"""

    def test_refused_handlers_are_listed_by_name_and_error_code(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """遊びの結果に ApplyGroupDecisionReachedHandler が OUTCOME_ALREADY_DECIDED で 2 回、NoteMonsterKillHandler が別の error_code で 1 回断られたとあると、run_end には合計 3 と名前の順に並んだ 2 行が、report.md には合計と内訳の 1 行が残る。"""
        refused = {
            ("NoteMonsterKillHandler", "GAME_WORLD.MONSTER_KILL_ALREADY_NOTED"): 1,
            ("ApplyGroupDecisionReachedHandler", "GAME_WORLD.OUTCOME_ALREADY_DECIDED"): 2,
        }
        monkeypatch.setattr(
            run_scenario_experiment,
            "prepare_game_world_play",
            lambda **_: _PlayStoppingWith(PlayStopped(RoundLimitReached()), refused),
        )
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert _run_end(out)["refused_handlers"] == {
            "total": 3,
            "counts": [
                {
                    "handler": "ApplyGroupDecisionReachedHandler",
                    "error_code": "GAME_WORLD.OUTCOME_ALREADY_DECIDED",
                    "count": 2,
                },
                {
                    "handler": "NoteMonsterKillHandler",
                    "error_code": "GAME_WORLD.MONSTER_KILL_ALREADY_NOTED",
                    "count": 1,
                },
            ],
        }
        assert (
            "- handlers refused by the world: 3 (ApplyGroupDecisionReachedHandler GAME_WORLD.OUTCOME_ALREADY_DECIDED: 2, "
            "NoteMonsterKillHandler GAME_WORLD.MONSTER_KILL_ALREADY_NOTED: 1)\n"
        ) in (out / "report.md").read_text()

    def test_run_without_refusals_records_zero(self, tmp_path: Path) -> None:
        """smoke_stub_game_world で 1 tick 回してハンドラがどれも断られないと、run_end には合計 0 と空の内訳が、report.md には 0 の 1 行が残る。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out), "--max-world-ticks", "1"])

        assert _run_end(out)["refused_handlers"] == {"total": 0, "counts": []}
        assert "- handlers refused by the world: 0\n" in (out / "report.md").read_text()

    def test_resumed_run_records_its_own_count(self, tmp_path: Path) -> None:
        """止めた run から続けた run の run_end と report.md にも、断られたハンドラの欄が 0 件で残る。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        main(["--profile", "smoke_stub_game_world", "--out", str(first), "--max-world-ticks", "1"])

        main(
            ["--profile", "smoke_stub_game_world", "--out", str(resumed), "--max-world-ticks", "1"]
            + ["--resume-from", str(first)]
        )

        assert _run_end(resumed)["refused_handlers"] == {"total": 0, "counts": []}
        assert "- handlers refused by the world: 0\n" in (resumed / "report.md").read_text()


class TestRefusedActionsInTheRunRecord:
    """run の入口が、世界に断られた行為を行為の種類と理由ごとに、選べなかった選択をツールの名前ごとに、run_end と report.md に別々の欄で残すことを保証する。"""

    def test_refused_actions_and_misfit_choices_are_listed_apart(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """遊びの結果に、移動が NOT_TOGETHER で 3 回・NO_ROUTE で 1 回、持ち物への操作が前提条件で 2 回断られ、travel_to が 2 回・fly が 1 回選べなかったとあると、run_end の 2 つの欄に合計と行為の種類・理由 (ツールの名前) の順に並んだ内訳が、report.md に 1 行ずつが残る。"""
        refused = {
            ("TRAVEL", "NOT_TOGETHER"): 3,
            ("INTERACT_WITH_CARRIED_ITEM", "PRECONDITION"): 2,
            ("TRAVEL", "GAME_WORLD.WHEREABOUTS.NO_ROUTE"): 1,
        }
        misfits = {"travel_to": 2, "fly": 1}
        monkeypatch.setattr(
            run_scenario_experiment,
            "prepare_game_world_play",
            lambda **_: _PlayStoppingWith(
                PlayStopped(RoundLimitReached()), refused_actions=refused, misfit_choices=misfits
            ),
        )
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert end["refused_actions"] == {
            "total": 6,
            "counts": [
                {"action": "INTERACT_WITH_CARRIED_ITEM", "reason": "PRECONDITION", "count": 2},
                {"action": "TRAVEL", "reason": "GAME_WORLD.WHEREABOUTS.NO_ROUTE", "count": 1},
                {"action": "TRAVEL", "reason": "NOT_TOGETHER", "count": 3},
            ],
        }
        assert end["misfit_choices"] == {
            "total": 3,
            "counts": [{"tool": "fly", "count": 1}, {"tool": "travel_to", "count": 2}],
        }
        report = (out / "report.md").read_text()
        assert (
            "- actions refused by the world: 6 (INTERACT_WITH_CARRIED_ITEM PRECONDITION: 2, "
            "TRAVEL GAME_WORLD.WHEREABOUTS.NO_ROUTE: 1, TRAVEL NOT_TOGETHER: 3)\n"
        ) in report
        assert "- choices that fit no offered action: 3 (fly: 1, travel_to: 2)\n" in report

    def test_run_without_refusals_records_zero_in_both(self, tmp_path: Path) -> None:
        """smoke_stub_game_world で 1 tick 回して行為が断られず選び損ねも無いと、run_end の 2 つの欄に合計 0 と空の内訳が、report.md に 0 の行が 1 行ずつ残る。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out), "--max-world-ticks", "1"])

        end = _run_end(out)
        assert (end["refused_actions"], end["misfit_choices"]) == (
            {"total": 0, "counts": []},
            {"total": 0, "counts": []},
        )
        report = (out / "report.md").read_text()
        assert "- actions refused by the world: 0\n" in report
        assert "- choices that fit no offered action: 0\n" in report


class TestMemoSourcesInTheGameWorld:
    """新しい世界の行動のツールで、メモの出どころに「前から知っていた」(known) が出ることを保証する (#2377)。"""

    def test_memo_source_offers_known_in_every_action_tool(self, tmp_path: Path) -> None:
        """smoke を回すと、prompt_dataset のツールの定義のうちメモの欄を持つものすべてで、出どころの選択肢に known が入る。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        toolset = json.loads((out / "prompt_dataset" / "toolsets.jsonl").read_text().splitlines()[0])
        sources = [
            tool["function"]["parameters"]["properties"]["memo"]["items"]["properties"]["source"]["enum"]
            for tool in toolset["tools"]
            if "memo" in tool["function"]["parameters"]["properties"]
        ]
        assert sources and all("known" in enum for enum in sources)


class TestGameWorldEndStateThroughTheRun:
    """run の入口が、終わりの世界と Being の記憶を OUT の下に残し、残した場所を run_end に書くことを保証する。"""

    def test_end_state_files_are_named_in_run_end(self, tmp_path: Path) -> None:
        """smoke を回すと、OUT/world.sqlite と OUT/beings.sqlite ができて run_end にその場所が載り、記憶の写しの beings/ は書かない。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert (end["world_sqlite"], end["beings_sqlite"]) == (str(out / "world.sqlite"), str(out / "beings.sqlite"))
        assert (out / "world.sqlite").exists() and (out / "beings.sqlite").exists()
        assert not (out / "beings").exists()
        assert "being_memory_files" not in end

    def test_beings_file_reopened_after_the_run_holds_each_persons_memory(self, tmp_path: Path) -> None:
        """smoke で 3 tick 回したあと OUT/beings.sqlite を開き直すと、4 人とも離れたあとの記憶のターン 4 と、書き起こしたエピソード 1 件が読める。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        def memory_of_everyone(session: BeingSession) -> dict[str, tuple[int, list[str]]]:
            return {
                name: (
                    session.memory_turns().current_turn(BeingId(name)),
                    [episode.episode_id for episode in session.episodes().list_by_being(BeingId(name))],
                )
                for name in ("gen", "haru", "mio", "sayo")
            }

        store = SqliteBeingStore.open(out / "beings.sqlite")
        try:
            stored = BeingScope(store, lambda events: None).run(memory_of_everyone)
        finally:
            store.close()
        assert {name: (turn, len(episode_ids)) for name, (turn, episode_ids) in stored.items()} == {
            name: (4, 1) for name in ("gen", "haru", "mio", "sayo")
        }

    def test_world_file_reopened_after_the_run_holds_the_cast_and_the_closed_rounds(self, tmp_path: Path) -> None:
        """smoke で 3 tick 回したあと OUT/world.sqlite を開き直すと、世界の行と並んで、4 人の配役と、閉じた巡り 3 の巡りが読める。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        connection = connect_world_file(out / "world.sqlite")
        try:
            scope = PlayScope(SqlitePlayStateStore.open(connection), lambda events: None)
            world = WorldId("mine_village_v2#1")
            people, closed = scope.run(
                lambda session: (
                    session.casts().get(world).people(),
                    session.turn_rounds().get(world).memento().closed_rounds,
                )
            )
            world_rows = connection.execute("SELECT COUNT(*) FROM world_state").fetchone()[0]
        finally:
            connection.close()
        assert sorted(p.value for p in people) == ["gen", "haru", "mio", "sayo"]
        assert closed == 3
        assert world_rows > 0

    def test_run_that_ends_at_the_round_limit_leaves_what_resuming_needs(self, tmp_path: Path) -> None:
        """smoke を既定のまま回すと、run_end に止め方「終わり」と 2 つの DB の場所が載り、巡りは終わりで止まり、beings.sqlite のチェックポイントは閉じた巡りの数 3 で、world.sqlite に乱数の状態が残る。"""
        out = tmp_path / "run"

        main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert end["stopped_as"] == "ended"
        assert (end["world_sqlite"], end["beings_sqlite"]) == (str(out / "world.sqlite"), str(out / "beings.sqlite"))
        assert _stored_rounds(out)["stopped_as"] == "ENDED"
        assert _beings_checkpoint(out) == "3"
        assert _world_random_state(out) is not None

    def test_run_interrupted_at_the_round_limit_stays_in_the_environment(self, tmp_path: Path) -> None:
        """PLAY_STOP_AT_ROUND_LIMIT を interrupt にして回すと、run_end の止め方は「中断」で、だれも環境から離れず、巡りは中断で止まり、Being は環境にいるまま。"""
        profile = json.loads((_REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json").read_text())
        out = tmp_path / "run"
        path = _profile(tmp_path, runtime_config={**profile["runtime_config"], "PLAY_STOP_AT_ROUND_LIMIT": "interrupt"})

        main(["--experiment-config", str(path), "--out", str(out)])

        end = _run_end(out)
        assert (end["outcome"], end["stopped_as"], end["left_environment"]) == (
            "ROUND_LIMIT_REACHED",
            "interrupted",
            [],
        )
        assert _stored_rounds(out)["stopped_as"] == "INTERRUPTED"
        assert _beings_checkpoint(out) == "3"
        with sqlite3.connect(out / "beings.sqlite") as connection:
            attachments = [
                json.loads(state)["attachment"]
                for (state,) in connection.execute("SELECT state FROM being_state WHERE kind = 'being'")
            ]
        assert len(attachments) == 4 and all(attachment is not None for attachment in attachments)

    def test_out_that_already_holds_beings_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """前の run の beings.sqlite が残った OUT を渡すと、どちらの記憶か分からなくなるので断る。"""
        out = tmp_path / "run"
        out.mkdir()
        (out / "beings.sqlite").write_bytes(b"")

        with pytest.raises(SystemExit) as stopped:
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert stopped.value.code == 2
        assert "beings.sqlite already exists" in capsys.readouterr().err

    def test_out_that_already_holds_a_world_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """前の run の world.sqlite が残った OUT を渡すと、どちらの終わりか分からなくなるので断る。"""
        out = tmp_path / "run"
        out.mkdir()
        (out / "world.sqlite").write_bytes(b"")

        with pytest.raises(SystemExit) as stopped:
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert stopped.value.code == 2
        assert "already exists" in capsys.readouterr().err

    def test_world_file_left_by_a_failed_preparation_is_removed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """組み立ての途中で断られても、作りかけの world.sqlite と beings.sqlite を残さず、同じ OUT でやり直せる。"""
        out = tmp_path / "run"

        def fails_after_making_the_world(**kwargs: object) -> object:
            out.mkdir(parents=True, exist_ok=True)
            (out / "world.sqlite").write_bytes(b"half made")
            (out / "beings.sqlite").write_bytes(b"half made")
            raise ValueError("the scenario needs fixing")

        monkeypatch.setattr(run_scenario_experiment, "prepare_game_world_play", fails_after_making_the_world)

        with pytest.raises(SystemExit):
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert not (out / "world.sqlite").exists()
        assert not (out / "beings.sqlite").exists()


def _interrupting_profile(tmp_path: Path) -> Path:
    profile = json.loads((_REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json").read_text())
    return _profile(tmp_path, runtime_config={**profile["runtime_config"], "PLAY_STOP_AT_ROUND_LIMIT": "interrupt"})


def _stored_state(out: Path) -> dict[str, object]:
    with sqlite3.connect(out / "world.sqlite") as world, sqlite3.connect(out / "beings.sqlite") as beings:
        short_term = {
            being_id: json.loads(state)
            for being_id, state in beings.execute(
                "SELECT being_id, state FROM being_state WHERE kind = 'short_term_memory'"
            )
        }
        return {
            "world_state": sorted(world.execute("SELECT kind, key, state FROM world_state")),
            "play_state": sorted(world.execute("SELECT kind, key, state FROM play_state")),
            "random_state": world.execute("SELECT random_state FROM world").fetchone()[0],
            "memory_turns": sorted(
                beings.execute("SELECT being_id, state FROM being_state WHERE kind = 'memory_turn'")
            ),
            # スタブは 1 回の run の中で呼び出しの番号を数えるので、run をまたいだ比べから外す
            "short_term_memories": _without_call_ids(short_term),
            "checkpoint": beings.execute("SELECT checkpoint FROM being_storage").fetchone()[0],
        }


def _without_call_ids(value: object) -> object:
    if isinstance(value, dict):
        return {key: "-" if key == "call_id" else _without_call_ids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_call_ids(item) for item in value]
    return value


class TestResumingAGameWorldRun:
    """run の入口が、止めた run の OUT を新しい OUT に写して続きから回し、続けられない OUT を断ることを保証する (#2346)。"""

    def test_three_ticks_resumed_for_three_more_leave_what_six_ticks_leave(self, tmp_path: Path) -> None:
        """中断で止めた 3 tick の run を開き直して 3 tick 続けると、通しで 6 tick 回した run と、世界の行・巡り・乱数・記憶のターン・短期記憶・チェックポイントが同じになる。"""
        profile = _interrupting_profile(tmp_path)
        first, resumed, whole = tmp_path / "first", tmp_path / "resumed", tmp_path / "whole"

        main(["--experiment-config", str(profile), "--out", str(first)])
        main(["--experiment-config", str(profile), "--out", str(resumed), "--resume-from", str(first)])
        main(["--experiment-config", str(profile), "--out", str(whole), "--max-world-ticks", "6"])

        assert _stored_state(resumed) == _stored_state(whole)
        end = _run_end(resumed)
        assert (end["resumed_from"], end["closed_rounds_at_start"], end["last_tick"]) == (str(first), 3, 6)

    def test_run_resumed_after_ending_enters_again_and_writes_only_what_is_new(self, tmp_path: Path) -> None:
        """終わりで止めた 3 tick の run を開き直して 3 tick 続けると、全員が入り直して回り、離れるときに新しい 6 つの出来事だけを書き、エピソードは 1 人 2 件になる。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"

        main(["--profile", "smoke_stub_game_world", "--out", str(first)])
        main(["--profile", "smoke_stub_game_world", "--out", str(resumed), "--resume-from", str(first)])

        end = _run_end(resumed)
        assert [left["experience_count"] for left in end["left_environment"]] == [6, 6, 6, 6]  # type: ignore[union-attr]
        with sqlite3.connect(resumed / "beings.sqlite") as beings:
            episodes = sorted(
                beings.execute("SELECT being_id, COUNT(*) FROM being_state WHERE kind = 'episode' GROUP BY being_id")
            )
        assert episodes == [("gen", 2), ("haru", 2), ("mio", 2), ("sayo", 2)]

    def test_resuming_leaves_the_stopped_run_as_it_was(self, tmp_path: Path) -> None:
        """続きから回しても、前の run の world.sqlite の巡りは閉じた巡り 3 のまま残る。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        main(["--profile", "smoke_stub_game_world", "--out", str(first)])

        main(["--profile", "smoke_stub_game_world", "--out", str(resumed), "--resume-from", str(first)])

        assert _stored_rounds(first)["closed_rounds"] == 3

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ("UPDATE being_storage SET checkpoint = '2'", "closed 3 rounds, but beings.sqlite has closed 2"),
            (
                "UPDATE being_state SET being_id = 'aki' WHERE kind = 'being' AND being_id = 'gen'",
                "beings.sqlite holds",
            ),
        ],
        ids=["checkpoint_behind", "another_being"],
    )
    def test_beings_file_that_does_not_match_the_world_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], change: str, message: str
    ) -> None:
        """beings.sqlite のチェックポイントが世界の巡りの数と違うか、配役にいない Being がいると、どちらのファイルの何が違うかを出して断る。"""
        first = tmp_path / "first"
        main(["--profile", "smoke_stub_game_world", "--out", str(first)])
        with sqlite3.connect(first / "beings.sqlite") as beings:
            beings.execute(change)

        with pytest.raises(SystemExit) as stopped:
            main(
                ["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "resumed"), "--resume-from", str(first)]
            )

        assert stopped.value.code == 2
        assert message in capsys.readouterr().err
        assert not (tmp_path / "resumed" / "world.sqlite").exists()

    def test_run_that_broke_off_without_stopping_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """巡りが止まっていない (巡りの途中で落ちた) world.sqlite からは、続きから回さずに断る。"""
        first = tmp_path / "first"
        main(["--profile", "smoke_stub_game_world", "--out", str(first)])
        with sqlite3.connect(first / "world.sqlite") as world:
            world.execute(
                "UPDATE play_state SET state = json_set(state, '$.stopped_as', NULL) WHERE kind = 'turn_rounds'"
            )

        with pytest.raises(SystemExit) as stopped:
            main(
                ["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "resumed"), "--resume-from", str(first)]
            )

        assert stopped.value.code == 2
        assert "was not stopped" in capsys.readouterr().err

    def test_run_stopped_with_a_round_left_open_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """巡りを開いたまま止まった古い OUT からは、例外の跡ではなく理由を出して断り、写しを残さない。"""
        first = tmp_path / "first"
        main(["--profile", "smoke_stub_game_world", "--out", str(first)])
        opened = json.dumps({"number": 4, "due": ["gen"], "finished": ["gen"]})
        with sqlite3.connect(first / "world.sqlite") as world:
            world.execute(
                "UPDATE play_state SET state = json_set(state, '$.open_round', json(?)) WHERE kind = 'turn_rounds'",
                (opened,),
            )

        with pytest.raises(SystemExit) as stopped:
            main(
                ["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "resumed"), "--resume-from", str(first)]
            )

        assert stopped.value.code == 2
        assert "stopped in the middle of round 4" in capsys.readouterr().err
        assert not (tmp_path / "resumed" / "world.sqlite").exists()

    @pytest.mark.parametrize(
        ("file", "change", "message"),
        [
            ("world.sqlite", "UPDATE world SET scenario_hash = 'another'", "scenario whose content differs"),
            ("world.sqlite", "UPDATE world SET storage_version = 1", "storage version 1"),
            ("beings.sqlite", "UPDATE being_storage SET storage_version = 99", "storage version [99]"),
        ],
        ids=["another_scenario", "old_world_file", "old_beings_file"],
    )
    def test_file_of_another_scenario_or_version_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], file: str, change: str, message: str
    ) -> None:
        """止めたあとでシナリオの中身が変わった run や、版の違うファイルからは、続きから回さずに、違いを出して断る。"""
        first = tmp_path / "first"
        main(["--profile", "smoke_stub_game_world", "--out", str(first)])
        with sqlite3.connect(first / file) as connection:
            connection.execute(change)

        with pytest.raises(SystemExit) as stopped:
            main(
                ["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "resumed"), "--resume-from", str(first)]
            )

        assert stopped.value.code == 2
        assert message in capsys.readouterr().err
        assert not (tmp_path / "resumed" / "world.sqlite").exists()

    @pytest.mark.parametrize("scenario", ["mine_village_v2.yaml", "station_drill_v2.yaml"])
    def test_run_stopped_before_spawned_monsters_were_noted_is_refused_before_any_call(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], scenario: str
    ) -> None:
        """湧いた獣を帳簿に書く前の版で止めた run は、獣のいる世界でもいない世界でも、保存の版の違いを出して断る。LLM は呼ばれず、新しい OUT には何も残らず、前の OUT の 2 つのファイルは 1 バイトも変わらない (#2602)。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        told = ["--profile", "smoke_stub_game_world", "--scenario", str(_SCENARIOS / scenario)]
        main([*told, "--out", str(first), "--max-world-ticks", "1"])
        with sqlite3.connect(first / "world.sqlite") as world:
            world.execute("UPDATE world SET storage_version = 3")
            world.execute(
                "UPDATE world_state SET version = 1, state = json_remove(state, '$.spawned')"
                " WHERE kind = 'monster_spawn_records'"
            )
        kept = [(first / name).read_bytes() for name in ("world.sqlite", "beings.sqlite")]

        with pytest.raises(SystemExit) as stopped:
            main([*told, "--out", str(resumed), "--resume-from", str(first)])

        assert stopped.value.code == 2
        assert f"written in storage version 3, but this code reads {STORAGE_VERSION}" in capsys.readouterr().err
        assert list(resumed.iterdir()) == []
        assert [(first / name).read_bytes() for name in ("world.sqlite", "beings.sqlite")] == kept

    def test_run_stopped_before_busy_people_noted_their_exertion_is_refused_before_any_call(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """行っている最中の人に、体を使うかを書く前の版で止めた run は、保存の版の違いを出して断る。LLM は呼ばれず、新しい OUT には何も残らず、前の OUT の 2 つのファイルは 1 バイトも変わらない (#2615)。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        main(["--profile", "smoke_stub_game_world", "--out", str(first), "--max-world-ticks", "1"])
        with sqlite3.connect(first / "world.sqlite") as world:
            world.execute("UPDATE world SET storage_version = 4")
            changed = world.execute(
                "UPDATE world_state SET version = 3, state = json_remove(state, '$.busy.busy.exertion')"
                " WHERE kind = 'person_vitals'"
            )
            assert changed.rowcount == 4
        kept = [(first / name).read_bytes() for name in ("world.sqlite", "beings.sqlite")]
        capsys.readouterr()

        with pytest.raises(SystemExit) as stopped:
            main(["--profile", "smoke_stub_game_world", "--out", str(resumed), "--resume-from", str(first)])

        assert stopped.value.code == 2
        assert f"written in storage version 4, but this code reads {STORAGE_VERSION}" in capsys.readouterr().err
        assert list(resumed.iterdir()) == []
        assert [(first / name).read_bytes() for name in ("world.sqlite", "beings.sqlite")] == kept

    def test_out_without_the_two_files_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """world.sqlite の無い OUT を続きの元に渡すと、止めた run の OUT を渡すよう断る。"""
        (tmp_path / "empty").mkdir()

        with pytest.raises(SystemExit) as stopped:
            main(
                [
                    "--profile",
                    "smoke_stub_game_world",
                    "--out",
                    str(tmp_path / "resumed"),
                    "--resume-from",
                    str(tmp_path / "empty"),
                ]
            )

        assert stopped.value.code == 2
        assert "Pass the OUT of a stopped game world run" in capsys.readouterr().err


class _GenCannotBeWritten(ScriptedEpisodeWriter):
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        if persona.name == "ゲン":
            raise EpisodeWritingGotNoUsableReply(
                "LlmApiCallException: Missing message content from aux JSON completion"
            )
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


def _writers_where_gen_cannot_be_written(settings: Any, capture: Any) -> GameWorldWriters:
    return GameWorldWriters(
        action_choosing=MurmuringActionChoosing(),
        episode_writer=_GenCannotBeWritten(),
        backstory_writer=ScriptedBackstoryWriter(),
    )


class TestLeavingWhenTheWritingCallFails:
    """離れるときの書き起こしの呼び出しが失敗しても、run が残りの人を離れさせて report まで作ることを保証する (#2560)。"""

    def test_run_counts_the_failure_and_writes_the_report(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ゲンの書き起こしだけ呼び出しが失敗すると、run は 0 で終わり、run_end と report.md に leaving_writing_failed: 1 が残り、ゲンの印だけ進まず、ほかの 3 人は書けている。"""
        monkeypatch.setattr(game_world_run, "game_world_writers", _writers_where_gen_cannot_be_written)
        out = tmp_path / "run"

        code = main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert code == 0
        end = _run_end(out)
        assert (end["outcome"], end["memory_writing_failures"]) == (
            "ROUND_LIMIT_REACHED",
            {"leaving_writing_failed": 1},
        )
        assert "memory writing failures: {'leaving_writing_failed': 1}" in (out / "report.md").read_text()
        left = {entry["person"]: entry for entry in end["left_environment"]}  # type: ignore[union-attr]
        assert left["gen"]["written_in_episodes_until"] is None
        assert "Missing message content" in left["gen"]["episodes_not_written_because"]
        assert [left[p]["written_in_episodes_until"] for p in ("haru", "mio", "sayo")] == [4, 4, 4]
        assert [left[p]["episodes_not_written_because"] for p in ("haru", "mio", "sayo")] == [None, None, None]

    def test_events_left_unwritten_are_written_when_leaving_next_time(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ゲンの書き起こしが失敗した run を開き直して回すと、次に離れるとき、ゲンは前の 6 つと新しい 6 つの出来事をまとめて書き、ほかの 3 人は新しい 6 つだけを書く。"""
        first, resumed = tmp_path / "first", tmp_path / "resumed"
        with monkeypatch.context() as failing:
            failing.setattr(game_world_run, "game_world_writers", _writers_where_gen_cannot_be_written)
            main(["--profile", "smoke_stub_game_world", "--out", str(first)])

        main(["--profile", "smoke_stub_game_world", "--out", str(resumed), "--resume-from", str(first)])

        end = _run_end(resumed)
        assert end["memory_writing_failures"] == {}
        counts = {entry["person"]: entry["experience_count"] for entry in end["left_environment"]}  # type: ignore[union-attr]
        assert counts == {"gen": 12, "haru": 6, "mio": 6, "sayo": 6}


class _ReleasingInTheThirdRound(MurmuringActionChoosing):
    def __init__(self, release: threading.Event) -> None:
        super().__init__()
        self._release = release

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        label = current_label()
        if label is not None and label.tick == 2:
            self._release.set()
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


class _BackstoryHeldUntilTheThirdRound(ScriptedBackstoryWriter):
    def __init__(self, release: threading.Event) -> None:
        super().__init__()
        self._release = release

    def write(self, **kwargs: Any) -> WrittenBackstory:
        assert self._release.wait(5)
        return super().write(**kwargs)


class TestMemoryWritingInTheRunOutput:
    """裏の書き起こしで起きたことが、数えて続けるものは report に、止めるものは run_end に、見分けられる名前で残ることを保証する (#2563)。"""

    @pytest.fixture(autouse=True)
    def _range_filled_every_two_turns(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(short_term_memory, "RECENT_TURNS", 2)
        monkeypatch.setattr(short_term_memory, "FOLD_TURNS", 1)
        monkeypatch.setattr(short_term_memory, "BACKSTORY_OVERDUE_TURNS", 1)

    def test_second_backstory_of_the_same_range_is_named_in_the_report(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """4 人のいきさつが遅れて同じ範囲が 2 つずつ届いても run は 0 で終わり、run_end と report.md に stale_backstory: 4 と、ほかの失敗と別の名前で残る。"""
        release = threading.Event()
        monkeypatch.setattr(
            game_world_run,
            "game_world_writers",
            lambda settings, capture: GameWorldWriters(
                action_choosing=_ReleasingInTheThirdRound(release),
                episode_writer=ScriptedEpisodeWriter(),
                backstory_writer=_BackstoryHeldUntilTheThirdRound(release),
            ),
        )
        out = tmp_path / "run"

        code = main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        assert (code, _run_end(out)["memory_writing_failures"]) == (0, {"stale_backstory": 4})
        assert "memory writing failures: {'stale_backstory': 4}" in (out / "report.md").read_text()

    def test_defect_is_named_in_the_run_end(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """書いたエピソードを記憶に入れる所が不具合で落ちると、run は例外で止まり、run_end は ERROR で、どのハンドラのどの段かと元の例外が残り、report.md は作られない。"""

        def broken(self: object, result: object) -> None:
            raise KeyError("a bug in our code")

        monkeypatch.setattr(WriteEpisodesHandler, "apply", broken)
        out = tmp_path / "run"

        with pytest.raises(MemoryWritingDefect):
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        end = _run_end(out)
        assert end["outcome"] == "ERROR"
        assert "MemoryWritingDefect" in str(end["error"])
        assert "WriteEpisodesHandler application_failed" in str(end["error"])
        assert "KeyError: 'a bug in our code'" in str(end["error"])
        assert not (out / "report.md").exists()


class _BackstoryNeverWritten(ScriptedBackstoryWriter):
    def write(self, **_: Any) -> WrittenBackstory:
        raise BackstoryWritingGotNoUsableReply("no usable reply")


class TestOldExperiencesForgottenWithoutABackstory:
    """いきさつが書けないまま上限で忘れた範囲が、だれの、いつまでの出来事かと一緒に run の記録に残ることを保証する (#2715)。"""

    @pytest.fixture(autouse=True)
    def _range_forgotten_in_the_fourth_turn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(short_term_memory, "RECENT_TURNS", 2)
        monkeypatch.setattr(short_term_memory, "FOLD_TURNS", 1)
        monkeypatch.setattr(short_term_memory, "FORCED_FOLD_TURNS", 4)
        monkeypatch.setattr(short_term_memory, "BACKSTORY_OVERDUE_TURNS", 100)

    def _run(self, out: Path, monkeypatch: pytest.MonkeyPatch, writer: ScriptedBackstoryWriter, ticks: int) -> None:
        monkeypatch.setattr(
            game_world_run,
            "game_world_writers",
            lambda settings, capture: GameWorldWriters(
                action_choosing=MurmuringActionChoosing(),
                episode_writer=ScriptedEpisodeWriter(),
                backstory_writer=writer,
            ),
        )
        assert main(["--profile", "smoke_stub_game_world", "--out", str(out), "--max-world-ticks", str(ticks)]) == 0

    def test_every_range_names_the_person_and_how_far_it_was_forgotten(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """いきさつが毎回書けず、4 ターンで上限に届く run を 5 巡り回すと、4 人がそれぞれ 4 巡り目に 1 巡り目までを、5 巡り目に 2 巡り目までを忘れたことが run_end に残り、report.md には人ごとの回数が出る。"""
        out = tmp_path / "run"

        self._run(out, monkeypatch, _BackstoryNeverWritten(), 5)

        forgotten: Any = _run_end(out)["forgotten_without_backstory"]
        assert {(one["person"], one["at_world_tick"], one["until_world_tick"]) for one in forgotten} == {
            (person, at, until) for person in ("gen", "haru", "mio", "sayo") for at, until in ((3, 0), (4, 1))
        }
        assert len(forgotten) == 8
        assert not any(one["backstory_came_later"] for one in forgotten)
        assert all(one["experience_count"] > 0 for one in forgotten)
        assert (
            "ranges of old experiences forgotten without a backstory: 8 (gen: 2, haru: 2, mio: 2, sayo: 2)\n"
            in (out / "report.md").read_text()
        )

    def test_written_backstories_leave_nothing_forgotten(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """いきさつが書ける run では、同じ長さを回しても、忘れた範囲は 0 と残る。"""
        out = tmp_path / "run"

        self._run(out, monkeypatch, ScriptedBackstoryWriter(), 5)

        assert _run_end(out)["forgotten_without_backstory"] == []
        assert "forgotten without a backstory: 0\n" in (out / "report.md").read_text()

    def test_backstory_that_arrives_after_the_forgetting_is_told_apart(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """4 人が同じターンまでを忘れたあとで、ハルのいきさつだけが届くと、ハルの範囲だけにあとから書けたと印が付き、report.md の忘れた数にはほかの 3 人だけが入る。"""
        release = threading.Event()

        class _OnlyHaruIsWrittenAfterForgetting(ScriptedBackstoryWriter):
            def write(self, **kwargs: Any) -> WrittenBackstory:
                assert release.wait(10)
                if kwargs["persona"].name != "ハル":
                    raise BackstoryWritingGotNoUsableReply("no usable reply")
                return super().write(**kwargs)

        original = short_term_memory.ShortTermMemory._forget_until
        forgetting: list[int] = []

        def forget(memory: Any, until_turn: int) -> Any:
            dropped = original(memory, until_turn)
            forgetting.append(until_turn)
            if len(forgetting) == 4:
                release.set()
            return dropped

        monkeypatch.setattr(short_term_memory.ShortTermMemory, "_forget_until", forget)
        out = tmp_path / "run"

        self._run(out, monkeypatch, _OnlyHaruIsWrittenAfterForgetting(), 4)

        forgotten: Any = _run_end(out)["forgotten_without_backstory"]
        assert [one["person"] for one in forgotten if one["backstory_came_later"]] == ["haru"]
        assert len(forgotten) == 4
        assert (
            "forgotten without a backstory: 3 (gen: 1, mio: 1, sayo: 1, backstory came later: 1)\n"
            in (out / "report.md").read_text()
        )


class TestCostsOfBackgroundCallsNotWritten:
    """裏の書き起こしの費用を trace に書けなかったことが、run を止めずに数として残ることを保証する (#2709)。"""

    def test_costs_written_and_not_written_are_counted_apart(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """エピソードを書くたびに費用を 2 件渡し、うち 1 件が書けない run は、最後まで進み、run_end と report.md に書けた 4 件と書けなかった 4 件が残り、trace の費用の行は 4 つになる。"""
        aux_calls = AuxCallsForwarded()
        original = run_scenario_experiment.aux_call_payload

        def payload(call: AuxLlmCall) -> dict[str, Any]:
            if not call.success:
                raise OSError("disk is full")
            return original(call)

        class _Costing(ScriptedEpisodeWriter):
            def write(self, **kwargs: Any) -> EpisodeContents:
                for success in (True, False):
                    aux_calls.record(
                        AuxLlmCall(
                            component=AuxLlmComponent.EPISODE_WRITING, model="m", wall_latency_ms=1, success=success
                        )
                    )
                return super().write(**kwargs)

        monkeypatch.setattr(run_scenario_experiment, "aux_call_payload", payload)
        monkeypatch.setattr(
            game_world_run,
            "game_world_writers",
            lambda settings, capture: GameWorldWriters(
                action_choosing=MurmuringActionChoosing(),
                episode_writer=_Costing(),
                backstory_writer=ScriptedBackstoryWriter(),
                aux_calls=aux_calls,
            ),
        )
        out = tmp_path / "run"

        assert main(["--profile", "smoke_stub_game_world", "--out", str(out)]) == 0

        end = _run_end(out)
        assert (end["aux_llm_calls_recorded"], end["aux_llm_calls_not_recorded"]) == (4, 4)
        assert "background LLM calls written to trace: 4 (not written: 4)" in (out / "report.md").read_text()
        assert (out / "trace.jsonl").read_text().count('"kind": "game_world.aux_llm_call"') == 4
