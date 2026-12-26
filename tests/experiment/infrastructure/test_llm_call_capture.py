from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingReply,
    ChooseAction,
    ChooseActionCommand,
    ToolCallReply,
)
from ai_rpg_world.being.domain.backstory_writer import (
    BackstoryWriter,
    BackstoryWritingGotNoUsableReply,
    WrittenBackstory,
)
from ai_rpg_world.being.domain.being_exceptions import (
    BackstoryWritingResponseException,
    EpisodeWritingResponseException,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import (
    EpisodeContents,
    EpisodeWriter,
    EpisodeWritingGotNoUsableReply,
)
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.game_world_run import game_world_writers
from ai_rpg_world.experiment.infrastructure.llm import litellm_client
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCaptureSink,
    reconstruct_request,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import (
    BackstoryWriterTellingNoUsableReply,
    CapturedActionChoosing,
    CountedPromptSink,
    EpisodeWriterTellingNoUsableReply,
    LabeledChooseAction,
    LabeledEpisodeWriter,
    LlmCallCapture,
    LlmCallLabel,
    PromptCapture,
    ResentChoices,
)
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_NAMED = re.compile(r"あなたは(.+?)、")


def _sink(out: Path) -> CountedPromptSink:
    return CountedPromptSink(
        PromptDatasetCaptureSink(run_dir=out, run_id="test", run_metadata={}, failure_policy="fail")
    )


def _calls(out: Path) -> list[dict[str, Any]]:
    dataset = out / "prompt_dataset"
    prompts = {
        r["system_prompt_id"]: r for r in map(json.loads, (dataset / "system_prompts.jsonl").read_text().splitlines())
    }
    toolsets = {r["toolset_id"]: r for r in map(json.loads, (dataset / "toolsets.jsonl").read_text().splitlines())}
    calls = []
    for row in map(json.loads, (dataset / "calls.jsonl").read_text().splitlines()):
        row["restored"] = reconstruct_request(row, prompts, toolsets)
        calls.append(row)
    return calls


def _named_in(call: dict[str, Any]) -> str:
    found = _NAMED.search(call["restored"]["messages"][0]["content"])
    assert found is not None
    return found.group(1)


def _play(writers: GameWorldWriters, capture: LlmCallCapture, *, round_limit: int) -> GameWorldPlay:
    return GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=writers,
        round_limit=round_limit,
        capture=capture,
    )


def _stub_writers(choosing: Any) -> GameWorldWriters:
    return GameWorldWriters(
        action_choosing=choosing, episode_writer=ScriptedEpisodeWriter(), backstory_writer=ScriptedBackstoryWriter()
    )


class _SwappedReplies(MurmuringActionChoosing):
    """ゲンの返事は、ミオが返したあとまで返さない。並べて呼ばれた 2 人の返事の順を、呼んだ順と入れ替える。"""

    def __init__(self) -> None:
        super().__init__()
        self._mio_returned = threading.Event()
        self.timed_out = False

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        name = _NAMED.search(messages[0]["content"]).group(1)  # type: ignore[union-attr]
        if name == "ゲン" and not self._mio_returned.wait(timeout=5):
            self.timed_out = True
        reply = super().choose_action(messages, tools, reasoning_off=reasoning_off)
        if name == "ミオ":
            self._mio_returned.set()
        return reply


class TestLlmCallsInThePromptDataset:
    """新しい世界の run が、LLM の呼び出しごとに、誰の・いつの・何の呼び出しかと全文を prompt_dataset に 1 行ずつ残すことを保証する。"""

    def test_one_row_per_finished_turn_with_the_full_request_and_reply(self, tmp_path: Path) -> None:
        """スタブで 2 巡り回すと、終えたターンと同じ 8 行が残り、1 行からシステムとユーザーのメッセージの全文、ツールの定義、選んだツールが読める。"""
        sink = _sink(tmp_path)
        capture = LlmCallCapture()

        result = _play(_stub_writers(MurmuringActionChoosing()), capture, round_limit=2).play(prompts=sink, run_id="t")

        calls = _calls(tmp_path)
        assert len(calls) == result.finished_turns == 8 == sink.recorded
        gens = next(c for c in calls if c["character_name"] == "ゲン")
        assert gens["phase"] == "choose_action" and gens["world_tick"] == 0
        assert [m["role"] for m in gens["restored"]["messages"]] == ["system", "user"]
        assert "【選べる操作】" in gens["restored"]["messages"][1]["content"]
        assert any(t["function"]["name"] == "speak" for t in gens["restored"]["tools"])
        assert gens["output"]["tool"] == "speak"

    def test_rows_name_the_right_person_when_replies_come_back_out_of_order(self, tmp_path: Path) -> None:
        """4 人が同時に考え、ゲンの返事がミオより後に返っても、どの行の人も、その行のプロンプトの人柄の名前と一致する。"""
        completion = _SwappedReplies()

        _play(_stub_writers(completion), LlmCallCapture(), round_limit=1).play(prompts=_sink(tmp_path), run_id="t")

        assert not completion.timed_out
        calls = _calls(tmp_path)
        assert len(calls) == 4
        assert all(c["character_name"] == _named_in(c) for c in calls)

    def test_failed_call_leaves_a_row_with_the_error(self, tmp_path: Path) -> None:
        """ゲンの呼び出しが例外で落ちても、ゲンの行は残り、落ちた理由が入る。"""

        class _GenFails(MurmuringActionChoosing):
            def choose_action(
                self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
            ) -> ActionChoosingReply:
                if "あなたはゲン、" in messages[0]["content"]:
                    raise ActionChoosingCallFailed("LlmApiCallException: no reply in 95 seconds")
                return super().choose_action(messages, tools, reasoning_off=reasoning_off)

        _play(_stub_writers(_GenFails()), LlmCallCapture(), round_limit=1).play(prompts=_sink(tmp_path), run_id="t")

        [gens] = [c for c in _calls(tmp_path) if c["character_name"] == "ゲン"]
        assert "no reply in 95 seconds" in json.dumps(gens["response"]["error"], ensure_ascii=False)

    def test_failing_to_write_keeps_the_play_and_counts_it(self, tmp_path: Path) -> None:
        """prompt_dataset に書けなくても遊びは最後まで進み、書けなかった数が残る。"""

        class _Broken(PromptDatasetCaptureSink):
            def record_call(self, **kwargs: Any) -> None:
                raise OSError("disk is full")

        sink = CountedPromptSink(_Broken(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy="fail"))

        result = _play(_stub_writers(MurmuringActionChoosing()), LlmCallCapture(), round_limit=1).play(
            prompts=sink, run_id="t"
        )

        assert (result.finished_turns, result.failed_choices) == (4, ())
        assert (result.llm_calls_recorded, result.llm_calls_not_recorded) == (0, 4)


def _tool_response(*_: Any, **kwargs: Any) -> SimpleNamespace:
    usage = SimpleNamespace(
        prompt_tokens=100, completion_tokens=10, prompt_tokens_details=SimpleNamespace(cached_tokens=0)
    )
    if "tools" in kwargs:
        call = SimpleNamespace(
            id="call_1",
            function=SimpleNamespace(
                name="speak", arguments=json.dumps({"reach": "ふつうの声で話す", "content": "ふむ"})
            ),
        )
        message = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="tool_calls")], usage=usage)
    message = SimpleNamespace(content=json.dumps({"backstory": "坑道で話した。", "episodes": []}), tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=usage)


class TestLiteLlmCallsInThePromptDataset:
    """LiteLLM で組んだ新しい世界が、行動を選ぶ呼び出しと書き起こしの呼び出しを、生の返事と誰のものかつきで残すことを保証する。実 endpoint は叩かない。"""

    def test_writing_calls_are_kept_with_whose_memory_they_are(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """20 巡り回すと、いきさつの書き起こしの行が、誰の記憶かの名前つきで残り、その行のプロンプトの人柄と一致する。行動を選ぶ行には生の返事が入る。偽の返事はいきさつの形をしていないので、4 人分を書けなかったと数えて最後まで回る (#2563)。"""
        monkeypatch.setattr(litellm_client, "_load_dotenv_if_available", lambda: None)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
        monkeypatch.setattr(litellm_client.litellm, "completion", _tool_response)
        capture = LlmCallCapture()
        settings = GameWorldPlaySettings.from_runtime_config(
            {"LLM_CLIENT": "litellm", "LLM_MODEL": "openrouter/deepseek/deepseek-v4.1-flash"}
        )

        result = _play(game_world_writers(settings, capture), capture, round_limit=20).play(
            prompts=_sink(tmp_path), run_id="t"
        )

        assert result.writing_failures == {"handler_failed": 4}

        calls = _calls(tmp_path)
        writing = [c for c in calls if c["phase"] == "backstory_writing"]
        assert writing
        assert all(
            c["character_name"] in c["restored"]["messages"][0]["content"] + c["restored"]["messages"][-1]["content"]
            for c in writing
        )
        choosing = next(c for c in calls if c["phase"] == "choose_action")
        assert choosing["response"]["raw"] is not None

    def test_configured_cap_is_in_the_choosing_and_episode_writing_rows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """LLM_MAX_OUTPUT_TOKENS=4096 の設定で組んだ遊びを 1 巡り回すと、行動を選ぶ行と、離れるときのエピソードの書き起こしの行のどちらも、request に max_tokens=4096 が残る (#2562)。"""
        monkeypatch.setattr(litellm_client, "_load_dotenv_if_available", lambda: None)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
        monkeypatch.setattr(litellm_client.litellm, "completion", _tool_response)
        capture = LlmCallCapture()
        settings = GameWorldPlaySettings.from_runtime_config(
            {
                "LLM_CLIENT": "litellm",
                "LLM_MODEL": "openrouter/deepseek/deepseek-v4.1-flash",
                "LLM_MAX_OUTPUT_TOKENS": "4096",
            }
        )

        _play(game_world_writers(settings, capture), capture, round_limit=1).play(prompts=_sink(tmp_path), run_id="t")

        assert {(c["phase"], c["request"]["kwargs"].get("max_tokens")) for c in _calls(tmp_path)} == {
            ("choose_action", 4096),
            ("episode_writing", 4096),
        }


def _writing_cut_off_while_thinking(*args: Any, **kwargs: Any) -> SimpleNamespace:
    if "tools" in kwargs:
        return _tool_response(*args, **kwargs)
    message = SimpleNamespace(content=None, tool_calls=None)
    usage = SimpleNamespace(
        prompt_tokens=100, completion_tokens=4096, prompt_tokens_details=SimpleNamespace(cached_tokens=0)
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="length")], usage=usage)


def _writing_without_episodes(*args: Any, **kwargs: Any) -> SimpleNamespace:
    reply = _tool_response(*args, **kwargs)
    if "tools" not in kwargs:
        reply.choices[0].message.content = json.dumps({"memories": []})
    return reply


class TestLeavingWithLiteLlmWritingCutOff:
    """LiteLLM で組んだ新しい世界で、離れるときの書き起こしが使えない応答を受けても、遊びが全員を離れさせて数えることを保証する (#2560)。"""

    def test_every_person_leaves_and_the_failures_are_counted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """書き起こしの応答が思考で上限に届いて中身が空でも、1 巡り回した遊びは例外を上げずに終わり、4 人とも理由つきで離れ、leaving_writing_failed: 4 と数える。"""
        monkeypatch.setattr(litellm_client, "_load_dotenv_if_available", lambda: None)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
        monkeypatch.setattr(litellm_client.litellm, "completion", _writing_cut_off_while_thinking)
        capture = LlmCallCapture()
        settings = GameWorldPlaySettings.from_runtime_config(
            {"LLM_CLIENT": "litellm", "LLM_MODEL": "openrouter/deepseek/deepseek-v4.1-flash"}
        )

        result = _play(game_world_writers(settings, capture), capture, round_limit=1).play()

        assert result.writing_failures == {"leaving_writing_failed": 4}
        assert [left.left.episodes.not_written_because for left in result.left_environment] == [
            "LlmApiCallException: Missing message content from aux JSON completion"
        ] * 4

    def test_replies_of_a_broken_shape_are_counted_too(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """書き起こしの応答が JSON としては読めるが episodes を持たないまま 2 回続いても、例外を上げずに 4 人とも理由つきで離れ、leaving_writing_failed: 4 と数える (#2563)。"""
        monkeypatch.setattr(litellm_client, "_load_dotenv_if_available", lambda: None)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
        monkeypatch.setattr(litellm_client.litellm, "completion", _writing_without_episodes)
        capture = LlmCallCapture()
        settings = GameWorldPlaySettings.from_runtime_config(
            {"LLM_CLIENT": "litellm", "LLM_MODEL": "openrouter/deepseek/deepseek-v4.1-flash"}
        )

        result = _play(game_world_writers(settings, capture), capture, round_limit=1).play()

        assert result.writing_failures == {"leaving_writing_failed": 4}
        reasons = [left.left.episodes.not_written_because for left in result.left_environment]
        assert len(reasons) == 4
        assert all(reason and reason.startswith("EpisodeWritingResponseException: ") for reason in reasons)


class _WritingAfterTheOther(EpisodeWriter):
    """2 人の書き起こしを裏のスレッドで同時に走らせ、互いが名札を付けたあとで呼び出しの文脈を作る。"""

    def __init__(self, capture: LlmCallCapture, both_labeled: threading.Barrier) -> None:
        self._capture = capture
        self._both_labeled = both_labeled
        self.captured: dict[str, PromptCapture | None] = {}

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        self._both_labeled.wait(timeout=5)
        self.captured[persona.name] = self._capture.capture()
        return EpisodeContents(contents=())


class TestLabelsOfWritingOnThreads:
    """書き起こしを裏のスレッドで同時に走らせても、各呼び出しの文脈が、そのスレッドで書いている人のものになることを保証する。"""

    def test_two_writers_at_once_get_their_own_labels(self, tmp_path: Path) -> None:
        """ゲンとサヨの書き起こしが同時に名札を付けても、ゲンの呼び出しはゲン、サヨの呼び出しはサヨの文脈になる。"""
        capture = LlmCallCapture()
        capture.attach(_sink(tmp_path), "t")
        inner = _WritingAfterTheOther(capture, threading.Barrier(2))
        people = {"ゲン": PersonId("gen"), "サヨ": PersonId("sayo")}

        def label_for(persona: Persona, purpose: str) -> LlmCallLabel:
            person = people[persona.name]
            return LlmCallLabel(person, persona.name, 1, BeingId(person.value), 5, purpose)

        writer = LabeledEpisodeWriter(inner, label_for=label_for)
        threads = [
            threading.Thread(
                target=writer.write,
                kwargs={"persona": Persona(name=name, speech="常体"), "persona_text": "", "events_text": "x"},
            )
            for name in people
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        assert {name: c.context.character_name for name, c in inner.captured.items() if c is not None} == {
            "ゲン": "ゲン",
            "サヨ": "サヨ",
        }


class _ThinkingAfterTheOther:
    """2 人の考える段を同時に走らせ、互いが名札を付けたあとで呼び出しの文脈を作る。"""

    def __init__(self, capture: LlmCallCapture, both_labeled: threading.Barrier) -> None:
        self._capture = capture
        self._both_labeled = both_labeled
        self.captured: dict[str, PromptCapture | None] = {}

    def prompt(self, command: Any) -> Any:
        return SimpleNamespace(being=command.being_id)

    def think(self, prompt: Any) -> Any:
        self._both_labeled.wait(timeout=5)
        self.captured[prompt.being.value] = self._capture.capture()
        return prompt


class TestLabelsOfThinkingOnThreads:
    """考える段を worker で同時に走らせても、各呼び出しの文脈が、そのスレッドで考えている人のものになることを保証する。"""

    def test_two_thinkers_at_once_get_their_own_labels(self, tmp_path: Path) -> None:
        """ゲンとミオが同時に名札を付けてから LLM を呼んでも、ゲンの呼び出しはゲン、ミオの呼び出しはミオの文脈になる。"""
        capture = LlmCallCapture()
        capture.attach(_sink(tmp_path), "t")
        inner = _ThinkingAfterTheOther(capture, threading.Barrier(2))
        names = {"gen": "ゲン", "mio": "ミオ"}

        def label_for(being_id: BeingId, purpose: str) -> LlmCallLabel:
            return LlmCallLabel(PersonId(being_id.value), names[being_id.value], 1, being_id, 0, purpose)

        choose = LabeledChooseAction(cast(ChooseAction, inner), label_for=label_for)
        prompts = [choose.prompt(cast(ChooseActionCommand, SimpleNamespace(being_id=BeingId(b)))) for b in names]
        threads = [threading.Thread(target=choose.think, args=(p,)) for p in prompts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        assert {b: c.context.character_name for b, c in inner.captured.items() if c is not None} == names


class _CutOffWhileThinking(MurmuringActionChoosing):
    """考えを入れた最初の呼び出しでは、ゲンとハルが考えの途中で打ち切られる。考えを止めた送り直しでは、ゲンは
    つぶやき、ハルはまた行動を返さない。40 tick の run の 4 件と同じく、本文もツールも無い返事にする。"""

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        name = _NAMED.search(messages[0]["content"]).group(1)  # type: ignore[union-attr]
        if name in ("ゲン", "ハル") and not reasoning_off:
            return ActionChoosingReply(tool_call=None, cut_off_while_reasoning=True)
        if name == "ハル":
            return ActionChoosingReply(tool_call=None)
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


class TestResentChoicesAreCounted:
    """新しい世界の run が、考えの途中で打ち切られて考えを止めて送り直した数と、送り直しでも選べなかった数を残すことを保証する (#2382)。"""

    def test_resent_choices_and_the_ones_still_without_a_move_are_counted(self, tmp_path: Path) -> None:
        """1 巡り回して、ゲンとハルが考えの途中で打ち切られ、送り直しでゲンだけが選べると、送り直しは 2 回、送り直しでも選べなかったのは 1 回と数え、4 人ともターンを終える。"""
        capture = LlmCallCapture()

        result = _play(_stub_writers(_CutOffWhileThinking()), capture, round_limit=1).play(
            prompts=_sink(tmp_path), run_id="t"
        )

        assert (result.choices_resent_without_thinking, result.resent_choices_still_without_a_move) == (2, 1)
        assert result.finished_turns == 4

    def test_resend_that_raised_is_counted_as_resent_without_a_move(self) -> None:
        """考えを止めた送り直しが例外で終わっても、送り直し 1 回、送り直しでも選べなかった 1 回と数え、例外はそのまま上に出る。"""

        class _ResendFails(MurmuringActionChoosing):
            def choose_action(
                self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
            ) -> ActionChoosingReply:
                raise TimeoutError("the provider did not answer")

        choosing = CapturedActionChoosing(_ResendFails(), LlmCallCapture())

        with pytest.raises(TimeoutError):
            choosing.choose_action([{"role": "user", "content": "x"}], [], reasoning_off=True)

        assert choosing.resent_choices() == ResentChoices(resent=1, still_without_a_move=1)

    def test_run_without_cut_offs_counts_no_resends(self, tmp_path: Path) -> None:
        """打ち切られる呼び出しの無い run では、送り直しも選べなかった送り直しも 0 と数える。"""
        result = _play(_stub_writers(MurmuringActionChoosing()), LlmCallCapture(), round_limit=1).play(
            prompts=_sink(tmp_path), run_id="t"
        )

        assert (result.choices_resent_without_thinking, result.resent_choices_still_without_a_move) == (0, 0)


class _EpisodeWriterRaising(EpisodeWriter):
    def __init__(self, error: Exception) -> None:
        self._error = error

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise self._error


class _BackstoryWriterRaising(BackstoryWriter):
    def __init__(self, error: Exception) -> None:
        self._error = error

    def write(self, **_: Any) -> WrittenBackstory:
        raise self._error


def _write_episodes_after(error: Exception) -> None:
    EpisodeWriterTellingNoUsableReply(_EpisodeWriterRaising(error)).write(
        persona=Persona(name="ゲン"), persona_text="", events_text="x"
    )


def _write_backstory_after(error: Exception) -> None:
    BackstoryWriterTellingNoUsableReply(_BackstoryWriterRaising(error)).write(
        persona=Persona(name="ゲン"), persona_text="", experiences=(), previous=None, until_turn=1, written_turn=2
    )


_EMPTY_REPLY = LlmApiCallException("Missing message content", error_code="LLM_AUX_JSON_EMPTY_CONTENT")


class TestWritersTellingNoUsableReply:
    """run が使う 2 つの書き手が、LLM から使える返事を得られなかったことだけを、数えて続ける例外に包み直すことを保証する (#2560、#2563)。"""

    @pytest.mark.parametrize(
        ("error", "told"),
        [
            (_EMPTY_REPLY, "^LlmApiCallException: Missing message content"),
            (EpisodeWritingResponseException("no episodes list"), "^EpisodeWritingResponseException: no episodes list"),
        ],
        ids=["call-failed", "broken-shape"],
    )
    def test_episode_writer_tells_it_got_no_usable_reply(self, error: Exception, told: str) -> None:
        """エピソードの LLM の呼び出しの失敗と返事の形の崩れは、元の型と本文を文に残した EpisodeWritingGotNoUsableReply になり、元の例外が原因に付く。"""
        with pytest.raises(EpisodeWritingGotNoUsableReply, match=told) as raised:
            _write_episodes_after(error)

        assert raised.value.__cause__ is error

    @pytest.mark.parametrize(
        ("error", "told"),
        [
            (_EMPTY_REPLY, "^LlmApiCallException: Missing message content"),
            (BackstoryWritingResponseException("no flow"), "^BackstoryWritingResponseException: no flow"),
        ],
        ids=["call-failed", "broken-shape"],
    )
    def test_backstory_writer_tells_it_got_no_usable_reply(self, error: Exception, told: str) -> None:
        """いきさつの LLM の呼び出しの失敗と返事の形の崩れは、元の型と本文を文に残した BackstoryWritingGotNoUsableReply になり、元の例外が原因に付く。"""
        with pytest.raises(BackstoryWritingGotNoUsableReply, match=told) as raised:
            _write_backstory_after(error)

        assert raised.value.__cause__ is error

    @pytest.mark.parametrize("write", [_write_episodes_after, _write_backstory_after], ids=["episodes", "backstory"])
    def test_other_errors_are_not_wrapped(self, write: Callable[[Exception], None]) -> None:
        """それ以外の例外は、ValueError のような広い型でも包まずにそのまま上げる。不具合として run を止めるため。"""
        for error in (KeyError("bug"), ValueError("bug")):
            with pytest.raises(type(error), match="bug"):
                write(error)

    @pytest.mark.parametrize(
        ("write", "told"),
        [
            (_write_episodes_after, EpisodeWritingGotNoUsableReply),
            (_write_backstory_after, BackstoryWritingGotNoUsableReply),
        ],
        ids=["episodes", "backstory"],
    )
    def test_payment_refusal_is_marked_on_the_wrapped_error(
        self, write: Callable[[Exception], None], told: type[Exception]
    ) -> None:
        """支払いの断り (LLM_PAYMENT_REQUIRED) を包んだ例外には refused_for_payment が付き、ほかの呼び出しの失敗や形の崩れには付かない。"""
        refused = LlmApiCallException("LLM aux JSON completion failed: 402", error_code="LLM_PAYMENT_REQUIRED")
        marks = []
        for error in (refused, _EMPTY_REPLY):
            with pytest.raises(told) as raised:
                write(error)
            marks.append(getattr(raised.value, "refused_for_payment"))

        assert marks == [True, False]
