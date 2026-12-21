from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldPlayResult, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCaptureSink
from ai_rpg_world.experiment.infrastructure.llm_call_capture import (
    CHOOSING_ACTION,
    WRITING_BACKSTORY,
    CountedPromptSink,
    LlmCallCapture,
    LlmCallLabel,
    labeled,
)
from ai_rpg_world.game_world.domain.person import PersonOutcomeDecidedEvent
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.experiment.infrastructure.station_drill_near_the_end import (
    PEOPLE,
    finish_the_last_task,
    is_mori,
    speak,
    station_drill_one_step_before_the_end,
)

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_NAMED = re.compile(r"あなたは(.+?)、")
_PROVIDER_ANSWER = "Bearer sk-not-a-real-key was rejected"

_Answer = Callable[[bool], ActionChoosingReply]


def _calls_tool(tool_name: str, **arguments: object) -> _Answer:
    return lambda reasoning_off: ActionChoosingReply(ToolCallReply(tool_name=tool_name, arguments=arguments))


def _cut_off_then(tool_name: str, **arguments: object) -> _Answer:
    resent = _calls_tool(tool_name, **arguments)
    return lambda reasoning_off: (
        resent(True) if reasoning_off else ActionChoosingReply(None, cut_off_while_reasoning=True)
    )


def _calls_nothing(reasoning_off: bool) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=None)


def _times_out(reasoning_off: bool) -> ActionChoosingReply:
    timeout = TimeoutError(_PROVIDER_ANSWER)
    raise ActionChoosingCallFailed(f"LlmApiCallException: {timeout}") from LlmApiCallException(
        str(timeout), cause=timeout
    )


_SAYS_HM = _calls_tool("speak", reach="ふつうの声で話す", content="ふむ")
_LIGHTS_THE_LAMP = _calls_tool("interact", target="カンテラ", how="油を足して灯す")


@final
class _AnsweringByPerson(ActionChoosingCompletion):
    def __init__(self, **answers: Sequence[_Answer]) -> None:
        self._answers = {name: list(planned) for name, planned in answers.items()}
        self._lock = threading.Lock()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        name = _NAMED.search(messages[0]["content"]).group(1)  # type: ignore[union-attr]
        with self._lock:
            planned = self._answers.get(name, [])
            answer = planned[0] if planned else _SAYS_HM
            reply_is_cut_off = False
            try:
                reply = answer(reasoning_off)
                reply_is_cut_off = reply.cut_off_while_reasoning
            finally:
                if planned and not reply_is_cut_off:
                    planned.pop(0)
        return reply


def _play(
    out: Path,
    choosing: ActionChoosingCompletion,
    *,
    round_limit: int,
    resume_from: Path | None = None,
    sink: PromptDatasetCaptureSink | None = None,
) -> GameWorldPlayResult:
    out.mkdir(exist_ok=True)
    if resume_from is not None:
        for kept in ("world.sqlite", "beings.sqlite"):
            shutil.copyfile(resume_from / kept, out / kept)
    play = GameWorldPlay(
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
        world_path=out / "world.sqlite",
        beings_path=out / "beings.sqlite",
        resuming=resume_from is not None,
    )
    return play.play(prompts=CountedPromptSink(sink or _sink(out)), run_id=out.name)


def _sink(out: Path) -> PromptDatasetCaptureSink:
    return PromptDatasetCaptureSink(run_dir=out, run_id=out.name, run_metadata={}, failure_policy="fail")


def _rows(out: Path, name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (out / "prompt_dataset" / name).read_text(encoding="utf-8").splitlines()]


def _results_of(out: Path, name: str) -> list[dict[str, Any]]:
    results = {row["llm_call_id"]: row["result"] for row in _rows(out, "turn_results.jsonl")}
    return [results[call["llm_call_id"]] for call in _rows(out, "calls.jsonl") if call["character_name"] == name]


class TestChoiceResultsInThePromptDataset:
    """新しい世界の run が、行動を選んだ LLM の呼び出しごとに、その選択がどうなったかを turn_results.jsonl に 1 行ずつ残すことを保証する。"""

    def test_every_choosing_call_has_one_result_of_the_same_person_and_tick(self, tmp_path: Path) -> None:
        """1 巡り回して 1 人が考えの途中で打ち切られて送り直すと、4 人の 5 回の呼び出しと同じ 5 行が残り、人と tick と llm_call_id が呼び出しの行と一致する。"""
        result = _play(tmp_path, _AnsweringByPerson(ゲン=[_cut_off_then("speak", content="うむ")]), round_limit=1)

        calls = {
            (c["llm_call_id"], c["run_id"], c["world_tick"], c["player_id"], c["character_name"])
            for c in _rows(tmp_path, "calls.jsonl")
            if c["phase"] == "choose_action"
        }
        rows = _rows(tmp_path, "turn_results.jsonl")
        assert {
            (r["llm_call_id"], r["run_id"], r["world_tick"], r["player_id"], r["result"]["character_name"])
            for r in rows
        } == calls
        assert len(rows) == len(calls) == 5 == result.choice_results_recorded

    def test_done_and_refused_actions_keep_kind_reason_and_the_text_shown_to_the_actor(self, tmp_path: Path) -> None:
        """ゲンが灯の残るうちにカンテラへ油を足し続けると、行えた手は DONE、断られた手は REFUSED と PRECONDITION で残り、断られたときの文は次の呼び出しのプロンプトに出た文と同じ。"""
        _play(tmp_path, _AnsweringByPerson(ゲン=[_LIGHTS_THE_LAMP] * 3), round_limit=4)

        results = _results_of(tmp_path, "ゲン")
        assert {(r["outcome"], r["action_kind"], r["reason_code"]) for r in results[:3]} == {
            ("DONE", "INTERACT_WITH_CARRIED_ITEM", None),
            ("REFUSED", "INTERACT_WITH_CARRIED_ITEM", "PRECONDITION"),
        }
        prompts = [
            c["prompt"]["messages"][1]["content"]
            for c in _rows(tmp_path, "calls.jsonl")
            if c["character_name"] == "ゲン"
        ]
        refused = next(i for i, r in enumerate(results) if r["outcome"] == "REFUSED")
        assert results[refused]["noticed"] in prompts[refused + 1]
        assert results[refused]["action_summary"] in prompts[refused + 1]

    def test_choices_that_never_became_an_action_are_told_apart(self, tmp_path: Path) -> None:
        """どこにも無い行き先は MISFIT、出していないツールは UNOFFERED_TOOL、崩れた思い出し方は OWN_TOOL_REFUSED で本人に出た文つき、ツールを呼ばない返事は NO_TOOL_CALL で文なしで残る。"""
        _play(
            tmp_path,
            _AnsweringByPerson(
                ゲン=[_calls_tool("travel_to", destination="月")],
                ハル=[_calls_tool("fly")],
                ミオ=[_calls_tool("episode_recall", handles="ep_1")],
                サヨ=[_calls_nothing],
            ),
            round_limit=1,
        )

        rows = [r["result"] for r in _rows(tmp_path, "turn_results.jsonl")]
        assert {(r["outcome"], r["tool"], r["noticed"] is None) for r in rows} == {
            ("MISFIT", "travel_to", False),
            ("UNOFFERED_TOOL", "fly", False),
            ("OWN_TOOL_REFUSED", "episode_recall", False),
            ("NO_TOOL_CALL", None, True),
        }

    def test_cut_off_call_and_its_resend_are_separate_rows(self, tmp_path: Path) -> None:
        """考えの途中で打ち切られた呼び出しは CUT_OFF_AND_RESENT、送り直した呼び出しは世界で行えた DONE として、別の行に残る。"""
        resent = _cut_off_then("speak", reach="ふつうの声で話す", content="うむ")

        _play(tmp_path, _AnsweringByPerson(ゲン=[resent]), round_limit=1)

        assert [(r["outcome"], r["tool"]) for r in _results_of(tmp_path, "ゲン")] == [
            ("CUT_OFF_AND_RESENT", None),
            ("DONE", "speak"),
        ]

    def test_warning_about_an_unused_argument_is_kept(self, tmp_path: Path) -> None:
        """話すのに使えない引数を書いた手は DONE で残り、本人に出た警告の文も残る。何も余らない手の警告は空。"""
        with_an_extra = _calls_tool("speak", reach="ふつうの声で話す", content="おい", reason="呼びたい")

        _play(tmp_path, _AnsweringByPerson(ゲン=[with_an_extra]), round_limit=1)

        [gens] = _results_of(tmp_path, "ゲン")
        [harus] = _results_of(tmp_path, "ハル")
        assert (gens["outcome"], gens["warnings"]) == (
            "DONE",
            ["「話す」では「reason」を指定できないので、使わなかった。"],
        )
        assert harus["warnings"] == []

    def test_words_said_with_the_action_are_kept_as_the_actor_remembers_them(self, tmp_path: Path) -> None:
        """油を足すのに添えて言った一言は、次のプロンプトの【直近の出来事】に出た行と同じ文で said に残る。話すで言った手と、一言を言わなかった手の said は空。"""
        lights = _calls_tool("interact", target="カンテラ", how="油を足して灯す", say_inline="灯りを足しておく")
        nowhere = _calls_tool("travel_to", destination="月", say_inline="月へ行こう")

        _play(tmp_path, _AnsweringByPerson(ゲン=[lights, nowhere]), round_limit=3)

        gens = _results_of(tmp_path, "ゲン")
        [said] = gens[0]["said"]
        prompts = [
            c["prompt"]["messages"][1]["content"]
            for c in _rows(tmp_path, "calls.jsonl")
            if c["character_name"] == "ゲン"
        ]
        assert "灯りを足しておく" in said
        assert [prompt.count(f"] {said}\n") for prompt in prompts[:2]] == [0, 1]
        assert (gens[1]["outcome"], gens[1]["said"]) == ("MISFIT", [])
        assert _results_of(tmp_path, "ハル")[0]["said"] == []

    def test_failed_call_keeps_the_error_type_but_not_the_providers_answer(self, tmp_path: Path) -> None:
        """時間切れで落ちた呼び出しは CALL_FAILED と元の例外の型の名前で残り、接続先の返事の文は書かない。"""
        _play(tmp_path, _AnsweringByPerson(ゲン=[_times_out]), round_limit=1)

        [gens] = _results_of(tmp_path, "ゲン")
        assert (gens["outcome"], gens["reason_code"]) == ("CALL_FAILED", "TimeoutError")
        assert _PROVIDER_ANSWER not in (tmp_path / "prompt_dataset" / "turn_results.jsonl").read_text()

    def test_resumed_run_continues_the_results_without_gaps_or_repeats(self, tmp_path: Path) -> None:
        """2 巡りで止めた run と、その続きの 2 巡りの行を並べると、tick 0 から 3 までの 4 人分の 16 行が、抜けも重なりも無く揃う。"""
        _play(tmp_path / "first", _AnsweringByPerson(), round_limit=2)
        _play(tmp_path / "rest", _AnsweringByPerson(), round_limit=2, resume_from=tmp_path / "first")

        rows = [r for part in ("first", "rest") for r in _rows(tmp_path / part, "turn_results.jsonl")]
        assert sorted((r["world_tick"], r["player_id"]) for r in rows) == [
            (tick, player) for tick in range(4) for player in range(1, 5)
        ]

    def test_failing_to_write_keeps_the_play_and_counts_it(self, tmp_path: Path) -> None:
        """turn_results.jsonl に書けなくても遊びは最後まで進み、呼び出しの行は残り、書けなかった数が残る。"""

        class _Broken(PromptDatasetCaptureSink):
            def record_turn_result(self, **_: Any) -> None:
                raise OSError("disk is full")

        broken = _Broken(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy="fail")

        result = _play(tmp_path, _AnsweringByPerson(), round_limit=1, sink=broken)

        assert (result.finished_turns, result.llm_calls_recorded) == (4, 4)
        assert (result.choice_results_recorded, result.choice_results_not_recorded) == (0, 4)


@final
class _OthersAnswerAfterTheEnd(ActionChoosingCompletion):
    def __init__(self, answer: _Answer) -> None:
        self._answer = answer
        self._world_ended = threading.Event()

    def receive(self, events: Sequence[DomainEvent]) -> None:
        if any(isinstance(event, PersonOutcomeDecidedEvent) for event in events):
            self._world_ended.set()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if is_mori(messages):
            return finish_the_last_task()
        assert self._world_ended.wait(10), "the world did not end while the others were choosing"
        return self._answer(reasoning_off)


class TestChoicesTheWorldNeverReceived:
    """世界が終わったあとに返った選択が、世界で行った行動と見分けられる形で残ることを保証する。"""

    def test_choices_returned_after_the_world_ended_are_marked_as_not_sent(self, tmp_path: Path) -> None:
        """モリの手で世界が終わると、モリの行は DONE、考えている途中だったほかの 7 人の行は NOT_SENT_TO_WORLD で、本人に出た文は無い。"""
        rows = self._results_when_the_others_answer(tmp_path, lambda _: speak("間に合わなかったひとこと"))

        assert [r["outcome"] for r in rows] == ["DONE"] + ["NOT_SENT_TO_WORLD"] * (PEOPLE - 1)
        assert {(r["tool"], r["noticed"]) for r in rows[1:]} == {("speak", None)}

    def test_calls_that_failed_after_the_world_ended_are_marked_as_failed(self, tmp_path: Path) -> None:
        """世界が終わったあとに、ほかの 7 人の呼び出しが時間切れで落ちても、7 行とも CALL_FAILED と元の例外の型の名前で残る。"""
        rows = self._results_when_the_others_answer(tmp_path, _times_out)

        assert [(r["outcome"], r["reason_code"]) for r in rows] == [("DONE", None)] + [
            ("CALL_FAILED", "TimeoutError")
        ] * (PEOPLE - 1)

    def _results_when_the_others_answer(self, tmp_path: Path, answer: _Answer) -> list[dict[str, Any]]:
        choosing = _OthersAnswerAfterTheEnd(answer)
        play = station_drill_one_step_before_the_end(tmp_path, choosing, ScriptedEpisodeWriter(), at_once=True)
        play.watch_committed_events(choosing)
        play.play(prompts=CountedPromptSink(_sink(tmp_path)), run_id="t")
        return [row["result"] for row in _rows(tmp_path, "turn_results.jsonl")]


class TestCallsBehindOneChoice:
    """LlmCallCapture が、行動を選んだ呼び出しだけを、その人の選択の結果と結ぶために覚えることを保証する。"""

    def test_memory_writing_call_of_the_same_person_is_not_taken_as_a_choosing_call(self, tmp_path: Path) -> None:
        """ゲンが行動を選んだあと、結果が決まる前に裏でゲンのいきさつを書く呼び出しがあっても、ゲンの選択の呼び出しは 1 つだけで、1 度取り出すと残らない。"""
        capture = LlmCallCapture()
        capture.attach(CountedPromptSink(_sink(tmp_path)), "t")
        gen = PersonId("gen")
        with labeled(LlmCallLabel(gen, "ゲン", 1, BeingId("being-gen"), 3, CHOOSING_ACTION)):
            chosen = capture.capture()
        with labeled(LlmCallLabel(gen, "ゲン", 1, BeingId("being-gen"), 3, WRITING_BACKSTORY)):
            capture.capture()

        calls = capture.take_choosing_calls(gen)

        assert chosen is not None and calls is not None
        assert calls.llm_call_ids == (chosen.context.llm_call_id,)
        assert capture.take_choosing_calls(gen) is None
