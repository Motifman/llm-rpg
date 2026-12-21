from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from scripts.run_scenario_experiment import main as run_experiment

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure import game_world_run, observations_written
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCaptureSink
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CountedPromptSink
from ai_rpg_world.experiment.infrastructure.random_action_choosing import RandomActionChoosing
from ai_rpg_world.experiment.infrastructure.recorded_end_state import Fate, ends_of_people, with_who_left_early
from ai_rpg_world.game_world.domain.perception.perception_cause import (
    ActionFailed,
    ActionTaken,
    PerceptionCause,
    TimePassed,
)
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import PersonId
from tests.experiment.infrastructure.station_drill_near_the_end import (
    ENDING,
    PEOPLE,
    finish_the_last_task,
    is_mori,
    speak,
    station_drill_one_step_before_the_end,
)


class _MoriFinishesTheLastTask(ActionChoosingCompletion):
    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        return finish_the_last_task() if is_mori(messages) else speak("うむ")


def _rows(out: Path, name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (out / "prompt_dataset" / name).read_text(encoding="utf-8").splitlines()]


class TestObservationsInThePromptDataset:
    """新しい世界の run が、1 つの行為や出来事から人ごとに届いた観測を、observations.jsonl の 1 行に残すことを保証する。"""

    def test_every_recorded_text_is_what_the_person_read(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """でたらめに選ぶスタブで 2 巡り回すと、1 巡り目の行にある観測は、時刻も人の呼び名も、2 巡り目にその人へ見せたプロンプトの文と同じ。行の数は run_end の数に合う。"""
        monkeypatch.setattr(
            game_world_run, "MurmuringActionChoosing", lambda: RandomActionChoosing(seed=0, explores=True)
        )
        run_experiment(["--profile", "smoke_stub_game_world", "--out", str(tmp_path), "--max-world-ticks", "2"])

        rows = _rows(tmp_path, "observations.jsonl")
        prompts = {
            call["being_id"]: call["prompt"]["messages"][1]["content"]
            for call in _rows(tmp_path, "calls.jsonl")
            if call["world_tick"] == 1
        }
        first = [one for row in rows if row["world_tick"] == 0 for one in row["observations"]]
        assert first
        for one in first:
            assert f"[{one['time']}] {one['text']}" in prompts[one["person_id"]]
        ending = json.loads((tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()[-1])["payload"]
        assert (ending["observations_recorded"], ending["observations_not_recorded"]) == (len(rows), 0)

    def test_one_occurrence_is_one_row_and_outcomes_keep_their_order(self, tmp_path: Path) -> None:
        """最後の点検が終わって世界が終わると、終わりの知らせは人数分の観測が入った 1 行になり、手を止めさせる目立つ知らせと印が付く。モリの手の行には行為の種類が入る。全員の結末が、決まった巡りと一緒に run の結果に残る。"""
        play = station_drill_one_step_before_the_end(
            tmp_path, _MoriFinishesTheLastTask(), ScriptedEpisodeWriter(), at_once=False
        )
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy="fail")

        result = play.play(prompts=CountedPromptSink(sink), run_id="t")

        rows = _rows(tmp_path, "observations.jsonl")
        [ending] = [row for row in rows if any(ENDING in one["text"] for one in row["observations"])]
        told = [one for one in ending["observations"] if ENDING in one["text"]]
        assert len({one["person_id"] for one in told}) == len(told) == PEOPLE
        assert {(one["route"], one["sense"], one["stands_out"], one["wants_wake"]) for one in told} == {
            ("environment_notice", "ANNOUNCEMENT", True, True)
        }
        assert "INTERACT_WITH_OBJECT" in {row["action_kind"] for row in rows}
        decided = game_world_run.run_summary(result)["outcomes_decided"]
        assert len({one["person"] for one in decided}) == len(decided) == PEOPLE
        assert {one["world_tick"] for one in decided} == {ending["world_tick"]}
        assert all(one["names_reader"] for one in told)

    def test_everyone_who_stayed_lived_to_the_end_whichever_side_won(self, tmp_path: Path) -> None:
        """点検が揃ってクルーが勝ち、インポスターが負けて世界が終わると、run の結果と world.sqlite から読む全員の終わりは「生きて終わった」になる。"""
        play = station_drill_one_step_before_the_end(
            tmp_path, _MoriFinishesTheLastTask(), ScriptedEpisodeWriter(), at_once=False
        )
        ending = game_world_run.run_summary(play.play())
        ends = ends_of_people(tmp_path / "world.sqlite")

        assert ends is not None and len(ends) == PEOPLE
        assert len({end.outcome_id for end in ends.values()}) == 2
        assert {end.fate for end in with_who_left_early(ends, [ending], {}).values()} == {Fate.REACHED_AN_OUTCOME_ALIVE}

    def test_failing_to_write_keeps_the_play_and_counts_it(self, tmp_path: Path) -> None:
        """observations.jsonl に書けなくても遊びは世界の終わりまで進み、書けなかった数が残る。"""

        class _Broken(PromptDatasetCaptureSink):
            def record_observations(self, **_: Any) -> None:
                raise OSError("disk is full")

        play = station_drill_one_step_before_the_end(
            tmp_path, _MoriFinishesTheLastTask(), ScriptedEpisodeWriter(), at_once=False
        )
        broken = _Broken(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy="fail")

        result = play.play(prompts=CountedPromptSink(broken), run_id="t")

        assert len(result.outcomes_decided) == PEOPLE
        assert result.observations_recorded == 0 and result.observations_not_recorded > 0

    def test_failing_to_put_the_row_together_keeps_the_play_and_counts_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """届いた観測を行にする途中で例外が出ても、書けなかったときと同じく、遊びは世界の終わりまで進み、残せなかった数に入る。"""

        def broken(_: object) -> str:
            raise LookupError("no name")

        monkeypatch.setattr(observations_written, "text_naming_people", broken)
        play = station_drill_one_step_before_the_end(
            tmp_path, _MoriFinishesTheLastTask(), ScriptedEpisodeWriter(), at_once=False
        )
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy="fail")

        result = play.play(prompts=CountedPromptSink(sink), run_id="t")

        assert len(result.outcomes_decided) == PEOPLE
        assert result.observations_recorded == 0 and result.observations_not_recorded > 0


class TestWhoseActAnObservationCameFrom:
    """行の action_kind が、行えた行為にも断られた行為にも入ることを保証する。"""

    @pytest.mark.parametrize(
        ("cause", "kind"),
        [
            (ActionTaken(PersonId("ada"), ActionKind.PICK_UP), "PICK_UP"),
            (ActionFailed(PersonId("ada"), ActionKind.PICK_UP), "PICK_UP"),
            (TimePassed(), None),
        ],
    )
    def test_refused_act_is_recorded_as_an_act_too(self, cause: PerceptionCause, kind: str | None) -> None:
        """人の行為から届いた観測なら、断られた行為でもその種類を残す。人の行為でなければ None。"""
        assert observations_written._action_kind(cause) == kind
