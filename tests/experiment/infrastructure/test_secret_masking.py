from __future__ import annotations

import json
import logging
import traceback
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from litellm import RateLimitError

from ai_rpg_world.being.application.choose_action import ActionChoosingCallFailed
from ai_rpg_world.experiment.infrastructure.llm import litellm_client
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCallContext,
    PromptDatasetCaptureSink,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CountedPromptSink, PromptCapture
from ai_rpg_world.experiment.infrastructure.secret_masking import MASKED, mask_secrets

_FAKE_SK = "sk-fake-0123456789abcdef"
_FAKE_PLAIN = "FAKEVALUE0123456789"
_FAKE_LETTERS = "fakevaluewithlettersonly"
_LITELLM = "ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion"


class TestSecretValuesAreMasked:
    """mask_secrets が、キーの値そのものを、書かれ方によらず文から消すことを保証する。"""

    @pytest.mark.parametrize("value", [_FAKE_SK, _FAKE_PLAIN, _FAKE_LETTERS])
    @pytest.mark.parametrize(
        "written",
        [
            "Bearer {} was rejected",
            "bearer {}",
            "Bearer\n  {}",
            "Bearer\\n{}",
            'Bearer "{}"',
            "Bearer%20{}",
            "Authorization: {}",
            "Authorization: Bearer {}",
            "authorization:\r\n Bearer {}",
            "Authorization: Basic {}==",
            "Authorization=Token {}",
            '{{"Authorization": "Bearer {}"}}',
            "{{'authorization': 'Bearer {}'}}",
            "[(b'Authorization', b'Bearer {}')]",
            "('Authorization', '{}')",
            "api_key={}",
            "api_key = '{}'",
            "api_key=\n{}",
            "api-key: {}",
            "x-api-key: {}",
            "OPENAI_API_KEY={}",
            "apiKey: {}",
            '{{"api_key": "{}", "model": "m"}}',
            '{{\\"api_key\\": \\"{}\\"}}',
            "https://example.com/v1?api_key={}&x=1",
            "https://example.com/v1?key={}",
            "https://example.com/v1?x=1&token={}",
            "https://example.com/v1?access_token={}",
            "api_key%3D{}",
            "api_key : {}",
            "api key: {}",
            "Incorrect API key provided: {}",
            "token={}",
            "client_secret={}",
            "password={}",
            '{{"token": "{}"}}',
            "Authorization: ApiKey {}",
            "Bearer: {}",
            "api_key=[{}]",
            "api_key=({})",
            "{{'api_key': ['{}']}}",
            "api_key=b'{}'",
            "Bearer (b'{}')",
            "api_key=SecretStr('{}')",
            "%22api_key%22%3A%22{}%22",
            "%22Authorization%22%3A%20%22Bearer%20{}%22",
            "%2522api_key%2522%253A%2522{}%2522",
            "https://example.com/v1%3Fkey%3D{}",
            "https://someone:{}@example.com/v1",
            "https://{}@example.com/v1",
        ],
    )
    def test_value_disappears_in_every_way_of_writing(self, written: str, value: str) -> None:
        """Bearer、ApiKey、Authorization、api_key、token、secret、password、JSON の中 (引用符を打ち消した形も)、引用符・かっこ・b'' つき、空白つき、URL の引数と利用者名、記号を % に変えた形、改行の前後のどの形でも、値は残らず、伏せた印が入り、もう 1 度通しても変わらない。"""
        masked = mask_secrets(written.format(value))

        assert value not in masked
        assert MASKED in masked
        assert mask_secrets(masked) == masked

    @pytest.mark.parametrize(
        "written",
        [
            "Incorrect API key provided: {}.",
            "key({})",
            '"{}"',
            "先頭の文{}続きの文",
            "line one\n{}\nline two",
        ],
    )
    def test_value_starting_with_sk_is_masked_without_any_name(self, written: str) -> None:
        """sk- で始まる値は、前に api_key などの名前が無くても、日本語にくっついていても消え、まわりの文は残る。"""
        assert mask_secrets(written.format(_FAKE_SK)).rstrip(".") == written.format(MASKED).rstrip(".")

    def test_every_value_in_one_text_is_masked(self) -> None:
        """1 つの文に値が 2 つあれば、2 つとも消える。"""
        masked = mask_secrets(f"api_key={_FAKE_PLAIN}, then Bearer {_FAKE_LETTERS}")

        assert masked == f"api_key={MASKED}, then Bearer {MASKED}"

    def test_known_secret_of_an_unknown_shape_is_masked(self) -> None:
        """形では見分けられないキーも、known_secret で渡せば、名前の無い文から消える。"""
        assert mask_secrets(f"rejected {_FAKE_LETTERS}!", known_secret=_FAKE_LETTERS) == f"rejected {MASKED}!"

    @pytest.mark.parametrize("written", ["api_key {}", "ApiKey {}", "password {}"])
    def test_value_placed_right_after_a_name_is_masked(self, written: str) -> None:
        """記号を挟まず名前のすぐあとに置かれた、数字を含む長い値は消える。"""
        assert mask_secrets(written.format(_FAKE_PLAIN)) == written.format(MASKED)

    def test_known_secret_written_for_a_url_is_masked(self) -> None:
        """known_secret は、記号を % に変えて書かれていても消える。"""
        assert (
            mask_secrets("rejected fake%2Fvalue%2Bletters", known_secret="fake/value+letters") == f"rejected {MASKED}"
        )


class TestOrdinaryTextIsKept:
    """mask_secrets が、キーを含まない文を 1 文字も変えないことを保証する。"""

    @pytest.mark.parametrize(
        "text",
        [
            "a bearer of bad news",
            "standard bearer responsibilities are listed below",
            "risk-0123456789 and task-0123456789 and disk-0123456789",
            "sk-learn is a library",
            "The api_key client option must be set either by passing api_key to the client",
            "api_key=None, authorization=null",
            "OPENAI_API_KEY is not set",
            "max_tokens=4096, completion_tokens: 1234567890",
            "RateLimitError: Error code: 429 - {'error': {'message': 'too many requests', 'code': 429}}",
            "LLM call exceeded wall-time cap 95.0s (LLM_CALL_WALL_CAP_SECONDS で調整可)",
            "鍵: 坑道の鍵を拾った。暗証番号は 0423。",
            "https://example.com/v1?model=gpt-5-mini&page=2",
            "authorization: missing",
            "api_key: invalid. password: required field",
            "api_key=missing, token=expired.",
            "authorization: AuthenticationError",
            "Bearer authentication required",
            "Unexpected token: identifier",
            "token 128000 exceeds the limit, eos_token=128001",
            "{'param': 'api_key', 'code': 'invalid_request_error', 'message': 'authentication failed'}",
        ],
    )
    def test_text_without_a_key_is_unchanged(self, text: str) -> None:
        """英語の普通の文、似た綴りの語、設定名だけの文、キーの名前のあとに状態や例外の名前を書いた文、数の欄、日本語の文は、そのまま返る。"""
        assert mask_secrets(text) == text

    def test_prompts_of_every_scenario_file_are_unchanged(self) -> None:
        """data/scenarios の新しい世界のシナリオの文は、1 文字も変わらない。"""
        files = sorted((Path(__file__).parents[3] / "data" / "scenarios").rglob("*.yaml"))

        assert files
        assert [f.name for f in files if mask_secrets(text := f.read_text(encoding="utf-8")) != text] == []

    @pytest.mark.parametrize("piece", ["a_", "api_key", "bearer ", "\\n", "token ", "%25", "://", "bearer (", "\\"])
    def test_long_text_is_read_without_slowing_down(self, piece: str) -> None:
        """キーの名前に似た綴りが 10 万字続く文も、試験の時間の上限のうちに、変えずに返す。"""
        text = piece * (100_000 // len(piece))

        assert mask_secrets(text) == text

    def test_short_placeholder_key_does_not_erase_ordinary_words(self) -> None:
        """キーの要らない接続先に渡す仮の値 EMPTY は、同じ綴りの語を消さない。"""
        assert mask_secrets("The response was EMPTY", known_secret="EMPTY") == "The response was EMPTY"


class _AuxCallsKept:
    def record(self, call: AuxLlmCall) -> None:
        pass


class _BrokenSink:
    def record(self, _: Any) -> None:
        raise OSError("cannot write")

    def record_call(self, **_: Any) -> None:
        raise OSError("cannot write")


def _provider_error() -> Exception:
    return RuntimeError(f"rejected {_FAKE_LETTERS} / Authorization: Bearer {_FAKE_SK}")


def _client(**settings: Any) -> LiteLLMClient:
    settings = {"aux_call_sink": _AuxCallsKept(), **settings}
    return LiteLLMClient(model="openai/gpt-5-mini", api_key=_FAKE_LETTERS, **settings)


def _context() -> PromptDatasetCallContext:
    return PromptDatasetCallContext(
        llm_call_id="c", run_id="t", world_id=None, being_id="b", player_id=1, persona_id="p",
        character_name="ゲン", turn_index=1,
    )  # fmt: skip


class TestFailedCallLeavesNoKey:
    """接続先の例外の文にキーが入っていても、LiteLLMClient の失敗の記録・ログ・例外の表示に残らないことを保証する。"""

    def test_choosing_action_leaves_no_key_in_the_record_the_log_or_the_exception(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """行動を選ぶ呼び出しが落ちると、calls.jsonl の行、ログ、上に出る例外を元の例外までたどった表示のどれにも、送ったキーと文の中のキーが無い。"""
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="t", run_metadata={})

        with patch(_LITELLM, side_effect=_provider_error()), pytest.raises(ActionChoosingCallFailed) as raised:
            _client().choose_action(
                [{"role": "user", "content": "x"}],
                [],
                reasoning_off=False,
                prompt_capture_context=PromptCapture(sink, _context()),
            )

        row = (tmp_path / "prompt_dataset" / "calls.jsonl").read_text()
        assert json.loads(row)["response"]["error"]["type"] == "RuntimeError"
        _assert_no_key(row, caplog, raised)

    def test_writing_episodes_leaves_no_key_in_the_log_or_the_exception(self, caplog: pytest.LogCaptureFixture) -> None:
        """書き起こしの呼び出しが落ちたときも、ログと例外の表示にキーが無い。"""
        with patch(_LITELLM, side_effect=_provider_error()), pytest.raises(LlmApiCallException) as raised:
            _client().complete_episode_writing_json([{"role": "user", "content": "x"}])

        assert isinstance(raised.value.cause, RuntimeError)
        _assert_no_key("", caplog, raised)

    @pytest.mark.parametrize("failure_policy", ["warn", "fail"])
    def test_failing_to_write_the_record_leaves_no_key(
        self, failure_policy: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """落ちた呼び出しの記録を calls.jsonl に書けないとき、書けなかったことはログに残り、そのログにも上に出る例外にもキーが無い。"""
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="t", run_metadata={}, failure_policy=failure_policy)
        (tmp_path / "prompt_dataset" / "calls.jsonl").mkdir()

        with patch(_LITELLM, side_effect=_provider_error()), pytest.raises(ActionChoosingCallFailed) as raised:
            _client().choose_action(
                [{"role": "user", "content": "x"}],
                [],
                reasoning_off=False,
                prompt_capture_context=PromptCapture(CountedPromptSink(sink), _context()),
            )

        assert "IsADirectoryError" in _logged(caplog)
        _assert_no_key("", caplog, raised)

    def test_failing_metrics_and_aux_sinks_leave_no_key(self, caplog: pytest.LogCaptureFixture) -> None:
        """落ちた呼び出しの計測と、書き起こしの費用の記録が書けないときも、そのログと上に出る例外にキーが無い。"""
        messages = [{"role": "user", "content": "x"}]
        client = _client(aux_call_sink=_BrokenSink())

        with patch(_LITELLM, side_effect=_provider_error()):
            with pytest.raises(LlmApiCallException) as choosing:
                client.invoke(messages, [], metrics_sink=_BrokenSink())
            with pytest.raises(LlmApiCallException) as writing:
                client.complete_episode_writing_json(messages)

        assert _logged(caplog).count("OSError: cannot write") == 2
        _assert_no_key("", caplog, choosing)
        _assert_no_key("", caplog, writing)

    def test_record_that_cannot_be_written_does_not_carry_the_provider_error(self) -> None:
        """記録の書き込みの例外がそのまま上に出るときも、その例外に、接続先の元の例外は付いていない。"""
        messages = [{"role": "user", "content": "x"}]
        capture = PromptCapture(_BrokenSink(), _context())

        with patch(_LITELLM, side_effect=_provider_error()):
            for call in (_client().choose_action, _client().complete_episode_writing_json):
                arguments = {"tools": [], "reasoning_off": False} if call.__name__ == "choose_action" else {}
                with pytest.raises(OSError) as raised:
                    call(messages, prompt_capture_context=capture, **arguments)
                shown = "".join(traceback.format_exception(raised.value))
                assert _FAKE_SK not in shown and _FAKE_LETTERS not in shown


class TestRetriedCallLeavesNoKey:
    """送り直しのあいだの表示に、キーが残らないことを保証する。"""

    def _rate_limited(self) -> RateLimitError:
        return RateLimitError(message=str(_provider_error()), llm_provider="p", model="m")

    def test_warning_before_a_retry_is_masked(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """送り直すたびに出る警告には、伏せた文が載る。"""
        monkeypatch.setattr(litellm_client.time, "sleep", lambda _: None)

        with patch(_LITELLM, side_effect=self._rate_limited()), pytest.raises(LlmApiCallException) as raised:
            _client(rate_limit_retry_attempts=1).invoke([{"role": "user", "content": "x"}], [])

        [warning] = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert "attempt=1/1" in warning and MASKED in warning
        _assert_no_key("", caplog, raised)

    def test_stopping_while_waiting_to_retry_shows_no_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """送り直しを待つあいだに Ctrl+C で止めても、その表示に、接続先の元の例外は付いていない。"""

        def stop(_: float) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(litellm_client.time, "sleep", stop)

        with patch(_LITELLM, side_effect=self._rate_limited()), pytest.raises(KeyboardInterrupt) as raised:
            _client().invoke([{"role": "user", "content": "x"}], [])

        shown = "".join(traceback.format_exception(raised.value))
        assert _FAKE_SK not in shown and _FAKE_LETTERS not in shown


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(logging.Formatter().format(record) for record in caplog.records)


def _assert_no_key(written: str, caplog: pytest.LogCaptureFixture, raised: Any) -> None:
    logged = _logged(caplog)
    shown = "".join(traceback.format_exception(raised.type, raised.value, raised.tb))
    assert "rejected" in logged and MASKED in logged and MASKED in shown
    for place in (written, logged, shown):
        assert _FAKE_SK not in place
        assert _FAKE_LETTERS not in place
