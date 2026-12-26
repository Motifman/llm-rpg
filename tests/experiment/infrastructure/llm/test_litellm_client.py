"""LiteLLMClient のテスト（正常・境界・例外・初期化）"""

import json
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture(autouse=True)
def isolate_litellm_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """開発者の .env / OPENAI_API_BASE / OPENROUTER_* がテスト混入しないようにする"""
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    # OpenRouter routing 系: 開発者のシェルで設定されていてもテスト挙動を汚さない
    monkeypatch.delenv("OPENROUTER_PROVIDER", raising=False)
    monkeypatch.delenv("OPENROUTER_QUANTIZATION", raising=False)
    # reasoning effort: 開発者シェルの LLM_REASONING_EFFORT がテストに混入すると
    # 既定 "none" 前提のアサーションが揺れるので隔離する。
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    monkeypatch.setattr(
        "ai_rpg_world.experiment.infrastructure.llm.litellm_client._load_dotenv_if_available",
        lambda: None,
    )


from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException


def _make_tool_call_response(name: str, arguments: dict):
    """litellm.completion が返す response のモックを組み立てる。"""
    func = MagicMock()
    func.name = name
    func.arguments = json.dumps(arguments) if arguments else "{}"
    tc = MagicMock()
    tc.function = func
    msg = MagicMock()
    msg.tool_calls = [tc]
    choice = MagicMock()
    choice.message = msg
    response = MagicMock()
    response.choices = [choice]
    return response


def _make_json_content_response(content: str):
    """tools なし completion が返す message.content response を組み立てる。"""
    msg = MagicMock()
    msg.content = content
    choice = MagicMock()
    choice.message = msg
    response = MagicMock()
    response.choices = [choice]
    return response


class TestLiteLLMClientInvoke:
    """invoke の正常・境界ケース"""

    @pytest.fixture
    def client(self):
        """API key を渡したクライアント。"""
        return LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")

    def test_invoke_returns_tool_call_when_litellm_returns_one(self, client):
        """litellm が 1 件の tool_call を返すとき、その name と arguments が返る"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            result = client.invoke(
                messages=[{"role": "user", "content": "test"}],
                tools=[{"type": "function", "function": {"name": "world_no_op", "parameters": {}}}],
                tool_choice="required",
            )
        assert result is not None
        assert result["name"] == "world_no_op"
        assert result["arguments"] == {}

    def test_invoke_returns_first_tool_call_when_multiple(self, client):
        """複数 tool_call は先頭だけ返し、捨てた件数を metrics に残す。"""
        captured = []

        class _Sink:
            def record(self, metrics):
                captured.append(metrics)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            func1 = MagicMock()
            func1.name = "first_tool"
            func1.arguments = '{"a": 1}'
            func2 = MagicMock()
            func2.name = "second_tool"
            func2.arguments = "{}"
            tc1 = MagicMock()
            tc1.function = func1
            tc2 = MagicMock()
            tc2.function = func2
            msg = MagicMock()
            msg.tool_calls = [tc1, tc2]
            choice = MagicMock()
            choice.message = msg
            resp = MagicMock()
            resp.choices = [choice]
            m_litellm.completion.return_value = resp

            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
                metrics_sink=_Sink(),
            )
        assert result is not None
        assert result["name"] == "first_tool"
        assert result["arguments"] == {"a": 1}
        assert captured[0].discarded_tool_calls == 1
        assert captured[0].tool_call_combination == ("first_tool", "second_tool")
        assert "a" not in captured[0].tool_call_combination

    def test_single_tool_call_records_zero_discarded_calls(self, client):
        """1 件だけ返った通常経路では discarded_tool_calls を 0 と記録する。"""
        captured = []

        class _Sink:
            def record(self, metrics):
                captured.append(metrics)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="auto",
                metrics_sink=_Sink(),
            )

        assert captured[0].discarded_tool_calls == 0
        assert captured[0].tool_call_combination is None

    def test_invoke_returns_none_when_tool_calls(self, client):
        """tool_calls が空のとき None を返す"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            msg = MagicMock()
            msg.tool_calls = []
            choice = MagicMock()
            choice.message = msg
            resp = MagicMock()
            resp.choices = [choice]
            m_litellm.completion.return_value = resp

            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is None

    def test_invoke_returns_none_when_choices_empty(self, client):
        """choices が空のとき None を返す"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            resp = MagicMock()
            resp.choices = []
            m_litellm.completion.return_value = resp

            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is None

    def test_invoke_passes_messages_tools_tool_choice_litellm(self, client):
        """messages, tools, tool_choice がそのまま litellm.completion に渡る"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("tool_a", {"k": "v"})
            msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "u"}]
            tools = [{"type": "function", "function": {"name": "tool_a", "parameters": {}}}]

            client.invoke(messages=msgs, tools=tools, tool_choice="required")

            m_litellm.completion.assert_called_once()
            call_kw = m_litellm.completion.call_args[1]
            assert call_kw["messages"] == msgs
            assert call_kw["tools"] == tools
            assert call_kw["tool_choice"] == "required"
            assert call_kw["model"] == "openai/gpt-5-mini"
            assert call_kw["api_key"] == "sk-dummy"
            assert "api_base" not in call_kw

    def test_invoke_passes_named_tool_choice_dict_litellm(self, client):
        """named tool_choice dict は文字列に潰さず、そのまま litellm.completion に渡す。"""
        named_choice = {
            "type": "function",
            "function": {"name": "assess_situation"},
        }
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("assess_situation", {"inner_thought": "見る"})

            client.invoke(messages=[], tools=[], tool_choice=named_choice)

            assert m_litellm.completion.call_args.kwargs["tool_choice"] == named_choice

    def test_openrouter_receives_session_id_without_changing_messages(self) -> None:
        """OpenRouter へ会話 ID を本文とは別の送信値として渡し、messages は同一物を保つ。"""
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4-flash",
            api_key="sk-dummy",
            api_base="https://openrouter.ai/api/v1",
        )
        messages = [
            {"role": "system", "content": "不変の指示"},
            {"role": "user", "content": "現在の局面"},
        ]
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})

            client.invoke(
                messages=messages,
                tools=[],
                session_id="run034:wstation_drill:p3",
            )

        kwargs = mock_completion.call_args.kwargs
        assert kwargs["session_id"] == "run034:wstation_drill:p3"
        assert kwargs["messages"] is messages

    def test_non_openrouter_does_not_receive_session_id(self) -> None:
        """OpenRouter 以外では会話 ID を送らず、他プロバイダの未対応引数にしない。"""
        client = LiteLLMClient(
            model="openai/gpt-5-mini",
            api_key="sk-dummy",
            api_base="https://api.openai.com/v1",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})

            client.invoke(messages=[], tools=[], session_id="run034:w1:p3")

        assert "session_id" not in mock_completion.call_args.kwargs

    @pytest.mark.parametrize(
        ("session_id", "expected_present"),
        [("run037:wstation_drill:p4", True), (None, False)],
    )
    def test_prompt_capture_records_whether_session_id_was_actually_sent(
        self,
        session_id: str | None,
        expected_present: bool,
    ) -> None:
        """prompt dataset の request.kwargs は実送信どおり ID の有無を記録する。"""

        class _CaptureSink:
            def __init__(self) -> None:
                self.calls = []

            def record_call(self, **kwargs) -> None:
                self.calls.append(kwargs)

        capture_sink = _CaptureSink()
        capture = SimpleNamespace(
            context=SimpleNamespace(llm_call_id="call-session-id"),
            sink=capture_sink,
        )
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4-flash",
            api_key="sk-dummy",
            api_base="https://openrouter.ai/api/v1",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})
            invoke_kwargs = {"prompt_capture_context": capture}
            if session_id is not None:
                invoke_kwargs["session_id"] = session_id

            client.invoke(messages=[], tools=[], **invoke_kwargs)

        request_kwargs = capture_sink.calls[0]["request_kwargs"]
        assert ("session_id" in request_kwargs) is expected_present
        if expected_present:
            assert request_kwargs["session_id"] == session_id

    def test_invoke_parses_invalid_json_arguments_as_empty_dict(self, client):
        """arguments が不正 JSON のときは arguments を {} として返す"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            func = MagicMock()
            func.name = "t"
            func.arguments = "not json"
            tc = MagicMock()
            tc.function = func
            msg = MagicMock()
            msg.tool_calls = [tc]
            choice = MagicMock()
            choice.message = msg
            resp = MagicMock()
            resp.choices = [choice]
            m_litellm.completion.return_value = resp

            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is not None
        assert result["name"] == "t"
        assert result["arguments"] == {}


class TestLiteLLMClientInvokeApiKey:
    """API key まわりの境界・例外"""

    def test_invoke_raises_when_api_key_set(self):
        """api_key が空のとき LlmApiCallException（LLM_API_KEY_MISSING）"""
        client_empty = LiteLLMClient(model="openai/gpt-5-mini", api_key="")
        with pytest.raises(LlmApiCallException) as exc_info:
            client_empty.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert exc_info.value.error_code == "LLM_API_KEY_MISSING"
        assert "OPENAI_API_KEY" in exc_info.value.message or "api_key" in exc_info.value.message.lower()

    def test_invoke_uses_env_var_when_api_key_none(self):
        """api_key が None のとき環境変数 OPENAI_API_KEY を使う"""
        with patch.dict("os.environ", {"OPENAI_API_KEY": "sk-from-env"}, clear=False):
            client = LiteLLMClient(model="openai/gpt-5-mini", api_key=None)
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("x", {})
            client.invoke(messages=[], tools=[], tool_choice="required")
            call_kw = m_litellm.completion.call_args[1]
            assert call_kw["api_key"] == "sk-from-env"


class TestLiteLLMClientOpenAiCompatibleApiBase:
    """OPENAI_API_BASE を使うローカル vLLM / OpenAI 互換ルート"""

    def test_invoke_uses_explicit_api_base(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """api_base は環境変数ではなく解決済み引数から受け取る。"""
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client._load_dotenv_if_available",
            lambda: None,
        )
        client = LiteLLMClient(
            model="openai/from-env-base",
            api_key="k",
            api_base="http://127.0.0.1:9999/v1",
        )
        assert client._api_base == "http://127.0.0.1:9999/v1"

    def test_invoke_sends_api_base_and_placeholder_key_when_key_empty(self):
        """api_base が指定され OPENAI_API_KEY が空でも litellm に api_base と EMPTY を渡す"""
        client = LiteLLMClient(
            model="openai/test-model",
            api_key="",
            api_base="http://127.0.0.1:9876/v1",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("x", {})
            client.invoke(messages=[{"role": "user", "content": "h"}], tools=[], tool_choice="required")
            kw = m_litellm.completion.call_args[1]
            assert kw["api_base"] == "http://127.0.0.1:9876/v1"
            assert kw["api_key"] == "EMPTY"

    def test_invoke_prefers_explicit_api_key_when_api_base_set(self):
        """api_base がある場合も明示的 api_key があればその値を優先する"""
        client = LiteLLMClient(
            model="openai/test-model",
            api_key="sk-local-secret",
            api_base="http://127.0.0.1:9876/v1",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("x", {})
            client.invoke(messages=[], tools=[], tool_choice="required")
            assert m_litellm.completion.call_args[1]["api_key"] == "sk-local-secret"

    def test_completion_base_kwargs_includes_api_base(self):
        """completion_base_kwargs に api_base が含まれる"""
        client = LiteLLMClient(
            model="openai/z",
            api_key="EMPTY",
            api_base="http://localhost:11434/v1",
        )
        kw = client.completion_base_kwargs()
        assert kw["api_base"] == "http://localhost:11434/v1"
        assert kw["api_key"] == "EMPTY"


class TestLiteLLMClientMaxRetriesZero:
    """OpenAI SDK default の max_retries=2 を明示的に 0 に固定する挙動を保証。

    背景: litellm 1.44 + openai SDK 1.x は max_retries 未指定だと
    DEFAULT_MAX_RETRIES=2 を黙って注入し、httpx.TimeoutException で exponential
    backoff retry (0.5s → 8s + jitter) する。timeout=90s でも 90+0.5+90+1+成功
    ≈ 222s に wall_time が膨らむ outlier が C run v3 で実機観測された。
    completion_base_kwargs() と invoke() の両方で max_retries=0 を渡すことを
    構造的に固定する。
    """

    def test_completion_base_kwargs_includes_max_retries_zero(self) -> None:
        """completion_base_kwargs の戻りに max_retries=0 が必ず含まれる。"""
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        kw = client.completion_base_kwargs()
        assert "max_retries" in kw, "max_retries key must be present to override SDK default"
        assert kw["max_retries"] == 0

    def test_invoke_passes_max_retries_zero_litellm(self) -> None:
        """invoke が litellm.completion を呼ぶとき max_retries=0 を渡す。"""
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("t", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
            call_kw = m_litellm.completion.call_args[1]
            assert "max_retries" in call_kw
            assert call_kw["max_retries"] == 0


class TestLiteLLMClientSelectiveRetry:
    """RateLimit / 一時 5xx だけアプリ層で backoff retry し、それ以外は即失敗する挙動を保証。

    背景: PR #454 で max_retries=0 を入れて SDK 透過 retry を全切りした (timeout
    outlier 対策)。しかしこれは副作用として 429/5xx も即失敗にしてしまい、
    実機で「ほぼ全 LLM call が 429 で死ぬ」状況が発生 (D run 第 1 回 14/148
    成功、9% 成功率)。本クラスは「timeout / auth は retry しない、RateLimit /
    5xx は短い backoff で retry する」二面性を構造的に保証する。
    """

    def test_rate_limit_error_is_retried_then_succeeds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """RateLimitError 1 回 → 2 回目で成功する場合、結果が返る。"""
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda _s: None,
        )
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = [
                _ll.RateLimitError("rate limited", "openai", "gpt-5-mini"),
                _make_tool_call_response("ok_tool", {"k": 1}),
            ]
            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is not None
        assert result["name"] == "ok_tool"
        assert m_litellm.completion.call_count == 2

    def test_injected_backoff_is_used_for_each_retry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """基準 0.05 秒を注入すると、2 回の待ちは 0.05 秒と 0.10 秒になる。"""
        slept: list[float] = []
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda seconds: slept.append(seconds),
        )
        client = LiteLLMClient(
            model="openai/gpt-5-mini",
            api_key="sk-x",
            rate_limit_retry_attempts=2,
            rate_limit_retry_base_sleep=0.05,
        )
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = _ll.RateLimitError("rate limited", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException):
                client.invoke(messages=[], tools=[], tool_choice="required")

        assert slept == [0.05, 0.10]

    def test_default_backoff_base_remains_two_seconds(self) -> None:
        """注入しない本番経路では、既定の待ち時間 2 秒を維持する。"""
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")

        assert client._rate_limit_retry_base_sleep == 2.0

    def test_rate_limit_exhausted_raises_llm_api_call_exception(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """全 retry 失敗 (default 3 回) で LlmApiCallException(error_code=LLM_RATE_LIMIT) を投げる。"""
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda _s: None,
        )
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = _ll.RateLimitError("rate limited", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        # default 3 attempts → 1 + 3 = 4 回 call (最初 1 回 + retry 3 回)
        assert m_litellm.completion.call_count == 4
        assert exc_info.value.error_code == "LLM_RATE_LIMIT"

    def test_timeout_is_retried(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """litellm.Timeout (= httpx.TimeoutException 由来) は retry されず即 raise。

        PR #454 の意図: timeout を retry すると wall_time が 3 倍まで膨らむ。
        次ターンで recover するのが正解で、SDK レベルでも app レベルでも
        retry してはならない。
        """
        slept: list[float] = []
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda s: slept.append(s),
        )
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = _ll.Timeout("timeout", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException):
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        # retry されないので 1 回だけ呼ばれ、sleep も発生しない
        assert m_litellm.completion.call_count == 1
        assert slept == []

    def test_authentication_error_is_retried(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """認証エラーは retry しても直らないので即失敗。"""
        slept: list[float] = []
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda s: slept.append(s),
        )
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = _ll.AuthenticationError("bad key", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        assert m_litellm.completion.call_count == 1
        assert slept == []
        assert exc_info.value.error_code == "LLM_AUTHENTICATION_ERROR"

    def test_retry_attempts_constructor_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """retry 回数は解決済み引数で上書きできる。"""
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda _s: None,
        )
        client = LiteLLMClient(
            model="openai/gpt-5-mini",
            api_key="sk-x",
            rate_limit_retry_attempts=1,
        )
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = _ll.RateLimitError("rate limited", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException):
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        # attempts=1 → 1 + 1 = 2 回 call
        assert m_litellm.completion.call_count == 2

    def test_internal_server_error_is_retried(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """500 系の一時的サーバエラーも retry 対象。"""
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda _s: None,
        )
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x")
        import litellm as _ll

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.completion.side_effect = [
                _ll.InternalServerError("500", "openai", "gpt-5-mini"),
                _make_tool_call_response("ok", {}),
            ]
            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is not None
        assert m_litellm.completion.call_count == 2


class TestLiteLLMClientInvokeExceptions:
    """invoke 時の LiteLLM 例外を LlmApiCallException に包む"""

    @pytest.fixture
    def client(self):
        return LiteLLMClient(
            model="openai/gpt-5-mini",
            api_key="sk-dummy",
            rate_limit_retry_base_sleep=0,
        )

    def test_litellm_authentication_error_raises_with_auth_code(self, client):
        """litellm.AuthenticationError のとき error_code が LLM_AUTHENTICATION_ERROR"""
        import litellm

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = litellm.AuthenticationError("invalid key", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(messages=[], tools=[], tool_choice="required")
        assert exc_info.value.error_code == "LLM_AUTHENTICATION_ERROR"
        assert exc_info.value.cause is not None

    def test_litellm_rate_limit_error_raises_with_rate_limit_code(self, client):
        """litellm.RateLimitError のとき error_code が LLM_RATE_LIMIT"""
        import litellm

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = litellm.RateLimitError("rate limited", "openai", "gpt-5-mini")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(messages=[], tools=[], tool_choice="required")
        assert exc_info.value.error_code == "LLM_RATE_LIMIT"
        assert exc_info.value.cause is not None

    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(
                lambda ll: ll.APIError(402, "in_flight_budget_exhausted", "openrouter", "x"), id="api-error-402"
            ),
            pytest.param(lambda ll: ll.APIError(402, "insufficient credits", "openai", "x"), id="other-provider"),
        ],
    )
    def test_http_402_raises_with_payment_required_code_without_retrying(self, client, error):
        """提供元を問わず HTTP 402 が返ると、送り直さずに 1 回で、error_code が LLM_PAYMENT_REQUIRED の例外になる。"""
        import litellm

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = error(litellm)
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(messages=[], tools=[], tool_choice="required")
        assert exc_info.value.error_code == "LLM_PAYMENT_REQUIRED"
        assert exc_info.value.refused_for_payment is True
        assert m_litellm.completion.call_count == 1

    def test_other_http_errors_are_not_payment_refusals(self, client):
        """HTTP 500 の APIError は、支払いの断りにせず LLM_API_CALL_FAILED のままにする。"""
        import litellm

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = litellm.APIError(500, "boom", "openrouter", "x")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(messages=[], tools=[], tool_choice="required")
        assert exc_info.value.error_code == "LLM_API_CALL_FAILED"
        assert exc_info.value.refused_for_payment is False

    def test_generic_exception_raises_with_api_call_failed_code(self, client):
        """その他の例外のとき error_code が LLM_API_CALL_FAILED"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = RuntimeError("network error")
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(messages=[], tools=[], tool_choice="required")
        assert exc_info.value.error_code == "LLM_API_CALL_FAILED"
        assert exc_info.value.cause is not None
        assert isinstance(exc_info.value.cause, RuntimeError)

    def test_failure_metrics_error_detail_reasoning_effort_included(self, client):
        """API 失敗時、sink に流す metrics に例外本文 (error_detail) と、その呼び出しで
        指定した reasoning_effort / tool_choice が載る。

        実 run v3coop_stagnation_002 で「Thinking mode does not support this tool_choice」
        という provider 400 本文がログにしか残らず trace から診断できなかった穴を塞ぐ。
        """
        sink = _RecordingSink()
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.side_effect = RuntimeError("Thinking mode does not support this tool_choice")
            with pytest.raises(LlmApiCallException):
                client.invoke(
                    messages=[],
                    tools=[],
                    tool_choice="required",
                    metrics_sink=sink,
                    reasoning_effort="low",
                )
        assert len(sink.records) == 1
        m = sink.records[0]
        assert m.success is False
        assert m.error_code == "LLM_REASONING_REQUIRED_UNSUPPORTED"
        assert "Thinking mode does not support this tool_choice" in m.error_detail
        assert "thinking を有効にした provider" in m.error_detail
        assert m.reasoning_effort == "low"
        assert m.tool_choice == "required"

    def test_success_metrics_reasoning_effort_tool_choice_included(self, client):
        """成功時も、その呼び出しの reasoning_effort / tool_choice を metrics に残す
        (熟考ターンか通常ターンかを trace で区別できるようにする)。error_detail は空。"""
        sink = _RecordingSink()
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
                metrics_sink=sink,
                reasoning_effort="low",
            )
        assert len(sink.records) == 1
        m = sink.records[0]
        assert m.success is True
        assert m.error_detail == ""
        assert m.reasoning_effort == "low"
        assert m.tool_choice == "required"

    def test_success_metrics_includes_call_phase(self, client):
        """LLM 呼び出し区分を metrics に載せ、2段階ターンの各呼び出しを trace で区別する。"""
        sink = _RecordingSink()
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(
                messages=[],
                tools=[],
                tool_choice="required",
                metrics_sink=sink,
                call_phase="assess_phase",
            )
        assert len(sink.records) == 1
        assert sink.records[0].phase == "assess_phase"


class TestLiteLLMClientJsonCompletion:
    """tools なし JSON completion のパース境界。"""

    @pytest.fixture
    def client(self):
        return LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")

    def test_json_completion_extracts_fenced_json(self, client):
        """vLLM がコードフェンス付き JSON を返しても object を抽出する。"""
        content = '```json\n{"interpreted": "意味", "recall_text": "回想"}\n```'
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_json_content_response(content)
            result = client.complete_short_term_summary_json(
                [{"role": "user", "content": "json"}],
            )
        assert result == {"interpreted": "意味", "recall_text": "回想"}

    def test_json_completion_disables_reasoning_even_when_client_uses_minimal(
        self,
    ) -> None:
        """補助 JSON 抽出は agent turn の minimal を継承せず、熟考を明示的に止める。"""
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4-flash",
            api_key="sk-dummy",
            reasoning_effort="minimal",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_json_content_response('{"ok": true}')
            client.complete_short_term_summary_json([{"role": "user", "content": "要約してください"}])

        kwargs = mock_completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"]["reasoning"] == {
            "effort": "none",
            "exclude": True,
        }
        assert kwargs["extra_body"]["thinking"] == {"type": "disabled"}

    def test_episode_writing_json_completion_sends_messages_without_thinking(self) -> None:
        """エピソードの書き起こしは json_object で送り、agent turn の熟考を継承せず止め、応答を dict で返す (#1626)。"""
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4-flash",
            api_key="sk-dummy",
            reasoning_effort="minimal",
        )
        messages = [{"role": "user", "content": "書き残してください"}]
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_json_content_response('{"episodes": []}')
            result = client.complete_episode_writing_json(messages)

        kwargs = mock_completion.call_args.kwargs
        assert result == {"episodes": []}
        assert kwargs["messages"] == messages
        assert kwargs["response_format"] == {"type": "json_object"}
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"]["thinking"] == {"type": "disabled"}


class TestLiteLLMClientInit:
    """コンストラクタのバリデーション"""

    def test_model_empty_raises_value_error(self):
        """model が空文字のとき ValueError"""
        with pytest.raises(ValueError, match="model must be a non-empty string"):
            LiteLLMClient(model="", api_key="sk-x")
        with pytest.raises(ValueError, match="model must be a non-empty string"):
            LiteLLMClient(model="   ", api_key="sk-x")

    def test_api_key_env_var_empty_raises_value_error(self):
        """api_key_env_var が空のとき ValueError"""
        with pytest.raises(ValueError, match="api_key_env_var must be a non-empty string"):
            LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x", api_key_env_var="")
        with pytest.raises(ValueError, match="api_key_env_var must be a non-empty string"):
            LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-x", api_key_env_var="   ")

    def test_api_key_str_raises_type_error(self):
        """api_key に str 以外を渡したとき TypeError"""
        with pytest.raises(TypeError, match="api_key must be str or None"):
            LiteLLMClient(model="openai/gpt-5-mini", api_key=123)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="api_key must be str or None"):
            LiteLLMClient(model="openai/gpt-5-mini", api_key=[])  # type: ignore[arg-type]

    def test_default_model_is_gpt5_mini(self):
        """デフォルトモデルは openai/gpt-5-mini"""
        client = LiteLLMClient(api_key="sk-x")
        assert client._model == "openai/gpt-5-mini"


class TestExtractTokenUsage:
    """_extract_token_usage が provider 別の cached_tokens 経路を全部拾える。"""

    def test_usage_missing_all_zero(self) -> None:
        """usage 属性が無い response は (0, 0, 0)。"""
        response = MagicMock(spec=[])  # usage 属性なし
        assert LiteLLMClient._extract_token_usage(response) == (0, 0, 0)

    def test_openai_vllm_prompt_tokens_details_cached_tokens(self) -> None:
        """OpenAI / vLLM 互換: usage.prompt_tokens_details.cached_tokens。"""
        details = MagicMock()
        details.cached_tokens = 320
        usage = MagicMock()
        usage.prompt_tokens = 500
        usage.completion_tokens = 40
        usage.prompt_tokens_details = details
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (500, 40, 320)

    def test_prompt_tokens_details_dict(self) -> None:
        """litellm は dict / object どちらでも返してくることがあるので両対応。"""
        usage = MagicMock()
        usage.prompt_tokens = 100
        usage.completion_tokens = 10
        usage.prompt_tokens_details = {"cached_tokens": 50}
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (100, 10, 50)

    def test_anthropic_cache_read_input_tokens(self) -> None:
        """Anthropic: usage.cache_read_input_tokens (prompt_tokens_details は無い)。"""
        usage = MagicMock(spec=["prompt_tokens", "completion_tokens", "cache_read_input_tokens"])
        usage.prompt_tokens = 800
        usage.completion_tokens = 50
        usage.cache_read_input_tokens = 600
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (800, 50, 600)

    def test_legacy_vllm_cached_tokens(self) -> None:
        """legacy fallback: usage.cached_tokens 直下 (prompt_tokens_details / cache_read_input_tokens 共に無い)。"""
        usage = MagicMock(spec=["prompt_tokens", "completion_tokens", "cached_tokens"])
        usage.prompt_tokens = 200
        usage.completion_tokens = 20
        usage.cached_tokens = 150
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (200, 20, 150)

    def test_cached_tokens_zero(self) -> None:
        """cache 系 field がどこにも無い response は cached_tokens=0。"""
        usage = MagicMock(spec=["prompt_tokens", "completion_tokens"])
        usage.prompt_tokens = 100
        usage.completion_tokens = 10
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (100, 10, 0)

    def test_cached_tokens_none_other_fallback(self) -> None:
        """prompt_tokens_details.cached_tokens=None でも他経路で 0 まで降りる。"""
        details = MagicMock(spec=["cached_tokens"])
        details.cached_tokens = None
        usage = MagicMock(spec=["prompt_tokens", "completion_tokens", "prompt_tokens_details"])
        usage.prompt_tokens = 100
        usage.completion_tokens = 10
        usage.prompt_tokens_details = details
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_token_usage(response) == (100, 10, 0)


class TestLiteLLMClientOpenRouterProviderRouting:
    """OpenRouter provider routing 設定の注入挙動。

    Gemma 4 31B のような複数 quantization (turbo=fp4 / fp8) を出す provider で、
    意図しない variant に routing されて tools / response_format が壊れるのを
    防ぐ。env 未設定なら何も注入しない後方互換を厳守する。
    """

    def test_env_unset_provider_routing_extra_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """OPENROUTER_* が無ければ provider routing は extra_body に乗らない。

        注: 別途 LLM_REASONING_EFFORT=none が default で reasoning/thinking を inject
        するため extra_body 自体は存在する。ここでは「provider routing が乗っていない」
        ことを assert する (既存テストの本来の意図はこちら)。
        """
        monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
        client = LiteLLMClient(model="openai/gpt-4o-mini", api_key="sk-x")
        assert client.openrouter_routing is None
        kwargs = client.completion_base_kwargs()
        eb = kwargs.get("extra_body")
        if eb is not None:
            assert "provider" not in eb
            assert "quantizations" not in eb

    def test_provider_config_uses_only(self) -> None:
        """DeepSeek を含む provider 指定は only で 1 社に固定する。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-x",
            openrouter_provider="DeepSeek",
        )
        routing = client.openrouter_routing
        assert routing == {"provider": {"only": ["DeepSeek"], "require_parameters": True}}

    def test_provider_and_quantization_are_both_included(self) -> None:
        """provider と quantization を同時に指定すると、両方の絞り込みと require_parameters が入る。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-x",
            openrouter_provider="DeepInfra",
            openrouter_quantization="fp8",
        )
        assert client.openrouter_routing == {
            "provider": {
                "only": ["DeepInfra"],
                "quantizations": ["fp8"],
                "require_parameters": True,
            }
        }

    def test_quantization_config_provider_not_included(self) -> None:
        """provider 指定無しなら only は付けず、quantization を絞って require_parameters を入れる。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-x",
            openrouter_quantization="fp8",
        )
        assert client.openrouter_routing == {"provider": {"quantizations": ["fp8"], "require_parameters": True}}

    def test_completion_base_kwargs_extra_body_injected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JSON 系経路は completion_base_kwargs() を踏むので、ここに入れば
        complete_*_json 全部に効く。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-x",
            openrouter_provider="DeepInfra",
            openrouter_quantization="fp8",
        )
        kwargs = client.completion_base_kwargs()
        eb = kwargs.get("extra_body")
        # provider routing が入っている (本テストの主眼)
        assert eb is not None
        assert eb["provider"] == {
            "only": ["DeepInfra"],
            "quantizations": ["fp8"],
            "require_parameters": True,
        }
        # reasoning は default OFF として乗っているはず (別テストで保証)

    def test_invoke_litellm_completion_extra_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """tool_choice='required' 経路でも extra_body が litellm に流れる。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-x",
            openrouter_provider="DeepInfra",
            openrouter_quantization="fp8",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("noop", {})
            client.invoke(messages=[{"role": "user", "content": "hi"}], tools=[{"x": 1}])
            assert mock_completion.called
            _, call_kw = mock_completion.call_args
            # provider routing が流れていることだけ assert (本テストの主眼)
            assert call_kw["extra_body"]["provider"] == {
                "only": ["DeepInfra"],
                "quantizations": ["fp8"],
                "require_parameters": True,
            }

    def test_returns_openrouter_routing_property(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """外部から property 経由で取った dict を mutate しても内部状態は壊れない。"""
        client = LiteLLMClient(model="m", api_key="sk-x", openrouter_provider="DeepInfra")
        snapshot = client.openrouter_routing
        assert snapshot is not None
        snapshot["provider"]["only"] = ["Hacked"]
        # 再取得しても汚染されていない
        assert client.openrouter_routing == {"provider": {"only": ["DeepInfra"], "require_parameters": True}}


def _make_tool_call_response_with_cost(name: str, arguments: dict, cost: float):
    """tool_call + usage.cost を持つ response (OpenRouter 想定)。"""
    func = MagicMock()
    func.name = name
    func.arguments = json.dumps(arguments) if arguments else "{}"
    tc = MagicMock()
    tc.function = func
    msg = MagicMock()
    msg.tool_calls = [tc]
    choice = MagicMock()
    choice.message = msg
    usage = MagicMock(spec=["prompt_tokens", "completion_tokens", "cost"])
    usage.prompt_tokens = 100
    usage.completion_tokens = 10
    usage.cost = cost
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    return response


class _RecordingSink:
    def __init__(self) -> None:
        self.records = []

    def record(self, metrics) -> None:  # type: ignore[no-untyped-def]
        self.records.append(metrics)


class TestLiteLLMClientOpenRouterCostTracking:
    """OpenRouter 経由のとき usage.cost を LlmCallMetrics.cost_usd に拾う。

    OpenRouter は ``extra_body.usage.include=True`` を付けると provider 宣告の
    USD コストを返す。直結 / vLLM では返ってこないので 0.0 維持。
    """

    def test_api_base_openrouter_usage_include_extra_body_included(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """api_base に 'openrouter.ai' を含む場合に限り usage.include を注入する。"""
        monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-or-x",
            api_base="https://openrouter.ai/api/v1",
        )
        kw = client.completion_base_kwargs()
        # usage.include が乗っていることだけ assert (本テストの主眼)
        assert kw["extra_body"]["usage"] == {"include": True}

    def test_api_base_openai_provider_routing_field(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """OpenAI / vLLM 直結では usage.include / provider 系は付けない。

        reasoning/thinking は別 axis (default OFF) で乗るので、ここでは
        provider routing と usage 系が漏れ出ていないことを保証する。
        """
        monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
        client = LiteLLMClient(
            model="openai/gpt-4o-mini",
            api_key="sk-x",
            api_base="https://api.openai.com/v1",
        )
        kw = client.completion_base_kwargs()
        eb = kw.get("extra_body")
        if eb is not None:
            assert "usage" not in eb
            assert "provider" not in eb

    def test_provider_routing_usage_include_same_extra_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """provider routing + api_base=openrouter の組み合わせで両方乗る。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-or-x",
            api_base="https://openrouter.ai/api/v1",
            openrouter_provider="DeepInfra",
            openrouter_quantization="fp8",
        )
        kw = client.completion_base_kwargs()
        eb = kw["extra_body"]
        # provider routing と usage.include が共存していることを assert
        # (reasoning/thinking は別テストの責務)
        assert eb["provider"] == {
            "only": ["DeepInfra"],
            "quantizations": ["fp8"],
            "require_parameters": True,
        }
        assert eb["usage"] == {"include": True}

    def test_response_usage_cost_metrics_cost_usd(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke 経路で response.usage.cost が LlmCallMetrics.cost_usd に入る。"""
        client = LiteLLMClient(
            model="openrouter/google/gemma-4-31b-it",
            api_key="sk-or-x",
            api_base="https://openrouter.ai/api/v1",
        )
        sink = _RecordingSink()
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response_with_cost("noop", {}, cost=0.0000089)
            client.invoke(
                messages=[{"role": "user", "content": "hi"}],
                tools=[{"x": 1}],
                metrics_sink=sink,
            )
        assert len(sink.records) == 1
        assert sink.records[0].cost_usd == pytest.approx(0.0000089)

    def test_usage_cost_provider_cost_usd_zero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """OpenAI 直結 / vLLM などで cost フィールドが無いとき 0.0 を維持。"""
        usage = MagicMock(spec=["prompt_tokens", "completion_tokens"])
        usage.prompt_tokens = 50
        usage.completion_tokens = 5
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_cost_usd(response) == 0.0

    def test_usage_all_none_cost_usd_zero(self) -> None:
        """usage がそもそも無い (失敗 response 等) でも例外を出さず 0.0。"""
        response = MagicMock()
        response.usage = None
        assert LiteLLMClient._extract_cost_usd(response) == 0.0

    def test_finds_usage_dict_provider_cost(self) -> None:
        """一部 provider 経路で usage が dict のまま返る場合の救済。"""
        response = MagicMock()
        response.usage = {"prompt_tokens": 10, "completion_tokens": 2, "cost": 0.0001}
        assert LiteLLMClient._extract_cost_usd(response) == pytest.approx(0.0001)


class TestLiteLLMClientTimeout:
    """PR #444: long-tail hang を打ち切る timeout 設定。

    PR #443 で 303 秒の異常 call が wall_time 38 分の主因と判明。litellm の
    既定 request_timeout=6000 (= 100 分) が silent に許容していたのが原因。
    本テスト群は LiteLLMClient が timeout を必ず litellm に渡すことを保証する。
    """

    def test_default_timeout_90(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """env / 引数指定なしなら default 90 秒 (long-tail を抑制する程度)。"""
        monkeypatch.delenv("LLM_REQUEST_TIMEOUT_SECONDS", raising=False)
        client = LiteLLMClient(model="openai/gpt-4o-mini", api_key="sk-x")
        assert client._timeout_seconds == 90.0

    def test_argument_timeout(self) -> None:
        """引数で timeout を明示できる。"""
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=30.0)
        assert client._timeout_seconds == 30.0

    def test_constructor_timeout_override(self) -> None:
        """constructor で timeout を override できる。"""
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=45.0)
        assert client._timeout_seconds == 45.0

    def test_timeout_argument_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """timeout 引数がそのまま使われる。"""
        monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "10")
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=120.0)
        assert client._timeout_seconds == 120.0

    def test_timeout_raises_value_error(self) -> None:
        """クライアント単体でも不正な timeout 引数は失敗する。"""
        with pytest.raises(ValueError):
            LiteLLMClient(model="m", api_key="sk-x", timeout_seconds="ten")  # type: ignore[arg-type]

    def test_completion_base_kwargs_timeout_included(self) -> None:
        """completionbasekwargs に timeout が含まれる。"""
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=60.0)
        kw = client.completion_base_kwargs()
        assert kw["timeout"] == 60.0

    def test_invoke_litellm_completion_timeout(self) -> None:
        """invoke が litellmcompletion に timeout を渡す。"""
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=45.0)
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("noop", {})
            client.invoke(messages=[{"role": "user", "content": "hi"}], tools=[{}])
            _, call_kw = mock_completion.call_args
            assert call_kw["timeout"] == 45.0


class TestLiteLLMClientReasoningEffort:
    """``reasoning_effort`` 引数による reasoning ON/OFF 制御の挙動を保証。

    背景: deepseek-v4-flash 等の reasoning model は default で effort=high が
    乗り、output token を 5-15x 膨らませる。``none`` は既存の二重無効化を維持し、
    有効な effort は OpenRouter 統一の形で ``extra_body`` に載せる。top-level の
    ``reasoning_effort`` は LiteLLM のモデル表に無いモデルで送る前に弾かれる (#1582)。
    """

    def test_default_reasoning_none_thinking_disabled_injects(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """未指定なら reasoning OFF + thinking disabled が extra_body に乗る。"""
        client = LiteLLMClient(model="m", api_key="sk-x")
        eb = client._build_extra_body()
        assert eb is not None
        assert eb["reasoning"]["effort"] == "none"
        assert eb["reasoning"]["exclude"] is True
        assert eb["thinking"] == {"type": "disabled"}

    def test_none_invoke_keeps_the_existing_request_contract(self) -> None:
        """effort=none は required・元 messages・従来の無効化 block を維持する。"""
        messages = [{"role": "user", "content": "行動してください"}]
        client = LiteLLMClient(
            model="m",
            api_key="sk-x",
            reasoning_effort="none",
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(messages=messages, tools=[], tool_choice="required")

        kwargs = mock_completion.call_args.kwargs
        assert kwargs["messages"] is messages
        assert kwargs["tool_choice"] == "required"
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {
            "reasoning": {"effort": "none", "exclude": True},
            "thinking": {"type": "disabled"},
        }

    @pytest.mark.parametrize("effort", ["minimal", "low", "medium", "high", "xhigh"])
    def test_enabled_effort_is_sent_in_extra_body_not_top_level_on_invoke(self, effort: str) -> None:
        """有効な effort を構築時に渡すと、invoke は extra_body の reasoning.effort だけで送り、
        top-level の reasoning_effort と thinking の無効化を送らない。"""
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4.1-flash",
            api_key="sk-x",
            reasoning_effort=effort,
        )
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )

        kwargs = mock_completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {"reasoning": {"effort": effort}}

    @pytest.mark.parametrize("effort", ["minimal", "low", "medium", "high", "xhigh"])
    def test_enabled_effort_is_sent_in_extra_body_not_top_level_on_base_kwargs(self, effort: str) -> None:
        """有効な effort を構築時に渡すと、completion_base_kwargs も extra_body の
        reasoning.effort だけを持ち、top-level の reasoning_effort を持たない。"""
        client = LiteLLMClient(model="m", api_key="sk-x", reasoning_effort=effort)

        kwargs = client.completion_base_kwargs()

        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {"reasoning": {"effort": effort}}

    def test_enabled_effort_passes_litellm_param_check_for_unlisted_model(self) -> None:
        """LiteLLM のモデル表で reasoning 対応と確かめられないモデルに medium を渡しても、
        invoke が組む引数は LiteLLM の送信前の引数検査で UnsupportedParamsError にならない。"""
        from litellm.utils import get_optional_params

        model = "openrouter/deepseek/deepseek-v4.1-flash"
        client = LiteLLMClient(model=model, api_key="sk-x", reasoning_effort="medium")
        tools = [{"type": "function", "function": {"name": "wait", "parameters": {}}}]
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=tools,
                tool_choice="required",
            )
        kwargs = mock_completion.call_args.kwargs
        sent_params = {
            key: kwargs[key] for key in ("tools", "tool_choice", "reasoning_effort", "extra_body") if key in kwargs
        }

        optional_params = get_optional_params(
            model="deepseek/deepseek-v4.1-flash",
            custom_llm_provider="openrouter",
            **sent_params,
        )

        assert optional_params["extra_body"]["reasoning"] == {"effort": "medium"}

    def test_empty_string_effort_sends_no_reasoning_field_on_invoke(self) -> None:
        """reasoning_effort="" のとき、invoke は top-level にも extra_body にも
        reasoning / thinking の欄を何も送らない。"""
        client = LiteLLMClient(model="m", api_key="sk-x", reasoning_effort="")
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("wait", {})
            client.invoke(messages=[{"role": "user", "content": "x"}], tools=[])

        kwargs = mock_completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert "extra_body" not in kwargs

    def test_empty_string_effort_sends_no_reasoning_field_on_base_kwargs(self) -> None:
        """reasoning_effort="" のとき、completion_base_kwargs は reasoning の欄を何も持たない。"""
        client = LiteLLMClient(model="m", api_key="sk-x", reasoning_effort="")

        kwargs = client.completion_base_kwargs()

        assert "reasoning_effort" not in kwargs
        assert "extra_body" not in kwargs

    def test_unknown_effort_raises_value_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """typo 防止 (silent fallback しない / PR #434 ポリシー継承)。"""
        with pytest.raises(ValueError, match="reasoning_effort"):
            LiteLLMClient(model="m", api_key="sk-x", reasoning_effort="extreme")

    def test_invoke_extra_body_reasoning_block(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke の litellm.completion 呼び出し時、extra_body に reasoning が乗る。"""
        client = LiteLLMClient(model="m", api_key="sk-x")
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            mock_completion.return_value = _make_tool_call_response("noop", {})
            client.invoke(messages=[{"role": "user", "content": "hi"}], tools=[{}])
            _, call_kw = mock_completion.call_args
            eb = call_kw["extra_body"]
            assert eb["reasoning"]["effort"] == "none"
            assert eb["thinking"] == {"type": "disabled"}

    def test_openrouter_routing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """provider routing + reasoning が同一 extra_body に並ぶ (どちらも保持)。"""
        client = LiteLLMClient(
            model="openrouter/x",
            api_key="sk-x",
            openrouter_provider="Baidu",
            openrouter_quantization="fp8",
        )
        eb = client._build_extra_body()
        assert eb is not None
        # provider routing
        assert eb["provider"]["only"] == ["Baidu"]
        assert eb["provider"]["quantizations"] == ["fp8"]
        # reasoning + thinking
        assert eb["reasoning"]["effort"] == "none"
        assert eb["thinking"] == {"type": "disabled"}


class TestLiteLLMClientWallTimeHardCap:
    """``wall_cap_seconds`` 引数による wall-time hard cap の挙動を保証。

    背景: httpx の `Timeout(read=90)` は per-recv 単位の wait であり、サーバが
    時々 1byte でも返せば永遠に待ち続ける (PR #463 後続調査で確定)。H run で
    timeout=90s 設定下に wall_latency=122s の outlier を観測。
    対策として ``concurrent.futures.ThreadPoolExecutor.result(timeout=)`` で
    アプリ層から wall-time を独立に強制する。
    """

    def test_default_wall_cap_timeout_seconds_five(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """未指定なら self._timeout_seconds + 5 が wall cap になる。"""
        client = LiteLLMClient(model="m", api_key="sk-x", timeout_seconds=60.0)
        assert client._wall_cap_seconds == 65.0

    def test_constructor_can_set_short_wall_cap(self) -> None:
        """45.0 秒に絞れる (全体律速を避ける用途)。"""
        client = LiteLLMClient(
            model="m",
            api_key="sk-x",
            timeout_seconds=90.0,
            wall_cap_seconds=45.0,
        )
        assert client._wall_cap_seconds == 45.0

    def test_wall_cap_raises_value_error_2(self) -> None:
        """クライアント単体でも不正な wall cap 引数は失敗する。"""
        with pytest.raises(ValueError):
            LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds="thirty")  # type: ignore[arg-type]

    def test_wall_cap_raises_value_error(self) -> None:
        """0 以下は意味がない (即 timeout = 1 回も呼べない) ので fail-fast。"""
        with pytest.raises(ValueError, match="must be greater than 0"):
            LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds=0)

    def test_wall_cap_over_call_litellm_timeout_packaged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """litellm.completion が遅延するときに wall cap で打ち切られ Timeout になる。

        Note: time.sleep を monkeypatch すると Python の time module 全体が
        変わってしまい test 内の sleep にも影響するので、ここでは monkeypatch
        を使わず threading.Event.wait で「絶対 sleep する」を実装する。
        """
        import threading

        # 短い wall cap で test (0.3s で確実に切れる)
        client = LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds=0.3)

        # Event.wait は monkeypatch されないので確実に N 秒 block する
        _block = threading.Event()

        def slow_completion(**_kw: Any) -> Any:
            _block.wait(timeout=3.0)  # wall cap (0.3s) を超える
            return _make_tool_call_response("noop", {})

        with patch(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion",
            side_effect=slow_completion,
        ):
            with pytest.raises(LlmApiCallException) as exc_info:
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        # litellm.Timeout に packaging されているはず (LlmApiCallException 経由)
        msg = str(exc_info.value)
        assert "wall-time cap" in msg or "Timeout" in msg, msg

    def test_the_caller_is_released_at_the_cap_not_at_the_call_end(self) -> None:
        """**打ち切りは呼び出し元を実際に解放する** (待ち時間で測る)。

        executor を ``with`` で囲むと退出が ``shutdown(wait=True)`` になり、
        cap で例外を投げても下位 call の完了まで戻ってこない。それでも
        「例外が出るか」だけを見るテストは緑のままなので、**時間を測って**
        hard cap の名に見合うことを固定する。

        実 run (供物競争) では cap 95 秒に対して 13 件が待ち切っており、
        run 時間の 16% を占めていた。
        """
        import threading

        client = LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds=0.2)
        _block = threading.Event()
        call_seconds = 2.0

        def slow_completion(**_kw: Any) -> Any:
            _block.wait(timeout=call_seconds)
            return _make_tool_call_response("noop", {})

        started = time.monotonic()
        with patch(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion",
            side_effect=slow_completion,
        ):
            with pytest.raises(LlmApiCallException):
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                )
        elapsed = time.monotonic() - started

        assert elapsed < call_seconds / 2, (
            f"cap 0.2s のはずが {elapsed:.1f}s 待っている "
            f"(下位 call は {call_seconds}s)。executor の shutdown が "
            "呼び出し元を待たせていないか"
        )
        _block.set()

    def test_call_wall_cap(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """wall cap 内に完走する call は普通に結果を返す。"""
        client = LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds=5.0)
        with patch(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion",
            return_value=_make_tool_call_response("ok", {}),
        ):
            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        assert result is not None
        assert result["name"] == "ok"

    def test_wall_cap_per_attempt_retry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """wall cap は各 attempt 個別に効き、retry 合算には適用されない。

        = 「最大 wall = (cap × retry 回数 + sleep 合計)」 ではあるが、
        正常 call が cap に引きずられて切られることはない。
        """
        monkeypatch.setattr(
            "ai_rpg_world.experiment.infrastructure.llm.litellm_client.time.sleep",
            lambda _s: None,
        )
        client = LiteLLMClient(model="m", api_key="sk-x", wall_cap_seconds=1.0)
        import litellm as _ll

        # 1 回目 RateLimit → 2 回目で成功 (それぞれ 0.1s 程度の short call)
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.RateLimitError = _ll.RateLimitError
            m_litellm.InternalServerError = _ll.InternalServerError
            m_litellm.ServiceUnavailableError = _ll.ServiceUnavailableError
            m_litellm.Timeout = _ll.Timeout
            m_litellm.completion.side_effect = [
                _ll.RateLimitError("rate limited", "openai", "m"),
                _make_tool_call_response("ok", {}),
            ]
            result = client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
        # 2 回目で成功 (= per-attempt wall cap は各 call に独立で適用される)
        assert result is not None
        assert result["name"] == "ok"


class TestLiteLLMClientReasoningEffortOverride:
    """invoke の per-call reasoning_effort override と reasoning_token 捕捉。

    案A (band-gated thinking) の基盤: 通常は構築時の既定 (env / none) で reasoning
    OFF のまま、詰まったターンだけ呼び出し単位で effort を上書きできることを保証する。
    """

    @pytest.fixture
    def client(self):
        return LiteLLMClient(model="openrouter/deepseek/deepseek-v4-flash", api_key="sk-dummy")

    def _completion_extra_body(self, m_litellm) -> dict:
        return m_litellm.completion.call_args.kwargs["extra_body"]

    @pytest.mark.parametrize("effort", ["minimal", "low", "medium", "high", "xhigh"])
    def test_invoke_override_with_enabled_effort_uses_extra_body(self, client, effort: str) -> None:
        """構築時が none でも、invoke の per-call override に有効な effort を渡すと、
        extra_body の reasoning.effort だけで送り、無効化の欄と top-level 引数を送らない。"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
                reasoning_effort=effort,
            )
            kwargs = m_litellm.completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {"reasoning": {"effort": effort}}

    def test_base_kwargs_override_with_enabled_effort_uses_extra_body(self, client) -> None:
        """completion_base_kwargs の per-call override に有効な effort を渡すと、
        extra_body の reasoning.effort だけを持ち、top-level 引数を持たない。"""
        kwargs = client.completion_base_kwargs(reasoning_effort="medium")

        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {"reasoning": {"effort": "medium"}}

    def test_invoke_override_with_empty_string_sends_no_reasoning_field(self, client) -> None:
        """構築時が none でも、invoke の per-call override に空文字を渡すと、
        その呼び出しは reasoning の欄を何も送らない。"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                reasoning_effort="",
            )
            kwargs = m_litellm.completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert "extra_body" not in kwargs

    def test_invoke_override_with_none_sends_only_disable_blocks(self) -> None:
        """構築時が medium でも、invoke の per-call override に none を渡すと、
        従来の無効化ブロックだけを送る。"""
        client = LiteLLMClient(model="m", api_key="sk-x", reasoning_effort="medium")
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                reasoning_effort="none",
            )
            kwargs = m_litellm.completion.call_args.kwargs
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"] == {
            "reasoning": {"effort": "none", "exclude": True},
            "thinking": {"type": "disabled"},
        }

    def test_invoke_without_override_keeps_construction_default_none(self, client):
        """reasoning_effort を渡さなければ、構築時の既定 (none) のまま送られる
        (= 既存挙動を壊さない・プレフィックスキャッシュ不変)。"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
            )
            eb = self._completion_extra_body(m_litellm)
            assert eb["reasoning"]["effort"] == "none"

    def test_default_minimal_is_recorded_with_zero_usage_fields(self) -> None:
        """既定 minimal と 0 件の cache/reasoning token を prompt dataset に残す。"""

        class _CaptureSink:
            def __init__(self) -> None:
                self.calls = []

            def record_call(self, **kwargs) -> None:
                self.calls.append(kwargs)

        capture_sink = _CaptureSink()
        capture = SimpleNamespace(
            context=SimpleNamespace(llm_call_id="call-thinking"),
            sink=capture_sink,
        )
        client = LiteLLMClient(
            model="openrouter/deepseek/deepseek-v4-flash",
            api_key="sk-x",
            reasoning_effort="minimal",
        )
        messages = [{"role": "user", "content": "行動してください"}]
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion") as mock_completion:
            response = _make_tool_call_response("wait", {})
            response.usage = MagicMock(spec=["prompt_tokens", "completion_tokens"])
            response.usage.prompt_tokens = 12
            response.usage.completion_tokens = 3
            mock_completion.return_value = response
            client.invoke(
                messages=messages,
                tools=[],
                tool_choice="required",
                prompt_capture_context=capture,
            )

        kwargs = mock_completion.call_args.kwargs
        assert kwargs["messages"] is messages
        assert kwargs["tool_choice"] == "required"
        assert "reasoning_effort" not in kwargs
        assert kwargs["extra_body"]["reasoning"] == {"effort": "minimal"}
        metrics = capture_sink.calls[0]["metrics"]
        assert metrics["reasoning_effort"] == "minimal"
        assert metrics["cached_tokens"] == 0
        assert metrics["reasoning_tokens"] == 0

    def test_invoke_rejects_unknown_reasoning_effort(self, client):
        """未知の reasoning_effort は silent fallback せず ValueError で弾く
        (PR #433 と同じ「不正値は落とす」方針)。"""
        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _make_tool_call_response("world_no_op", {})
            with pytest.raises(ValueError):
                client.invoke(
                    messages=[{"role": "user", "content": "x"}],
                    tools=[],
                    tool_choice="required",
                    reasoning_effort="bogus",
                )

    def test_extract_reasoning_tokens_reads_completion_tokens_details(self):
        """usage.completion_tokens_details.reasoning_tokens を best-effort で取り出す。"""
        usage = MagicMock()
        details = MagicMock()
        details.reasoning_tokens = 42
        usage.completion_tokens_details = details
        response = MagicMock()
        response.usage = usage
        assert LiteLLMClient._extract_reasoning_tokens(response) == 42

    def test_extract_reasoning_tokens_returns_zero_when_absent(self):
        """reasoning_tokens が無い provider では 0 に縮退する (例外を投げない)。"""
        response = MagicMock()
        response.usage = MagicMock(spec=[])  # no completion_tokens_details
        assert LiteLLMClient._extract_reasoning_tokens(response) == 0

    @pytest.mark.parametrize(
        "finish_reason, expected", [("length", "length"), ("tool_calls", "tool_calls"), (None, None)]
    )
    def test_invoke_emits_finish_reason_in_metrics(self, client, finish_reason, expected):
        """応答の choices[0].finish_reason が、LlmCallMetrics と prompt dataset の metrics に載る。無ければ None。"""
        captured = []
        recorded = []

        class _Sink:
            def record(self, m):
                captured.append(m)

        class _CaptureSink:
            def record_call(self, **kwargs):
                recorded.append(kwargs["metrics"])

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            resp = _make_tool_call_response("world_no_op", {})
            resp.choices[0].finish_reason = finish_reason
            m_litellm.completion.return_value = resp
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
                metrics_sink=_Sink(),
                prompt_capture_context=SimpleNamespace(sink=_CaptureSink(), context=SimpleNamespace(llm_call_id="c1")),
            )
        assert captured[0].finish_reason == expected
        assert recorded[0]["finish_reason"] == expected

    def test_invoke_emits_reasoning_tokens_in_metrics(self, client):
        """reasoning_tokens が metrics_sink 経由の LlmCallMetrics に載る。"""
        captured = []

        class _Sink:
            def record(self, m):
                captured.append(m)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            resp = _make_tool_call_response("world_no_op", {})
            usage = MagicMock()
            details = MagicMock()
            details.reasoning_tokens = 33
            usage.completion_tokens_details = details
            usage.prompt_tokens = 100
            usage.completion_tokens = 50
            usage.prompt_tokens_details = None
            resp.usage = usage
            m_litellm.completion.return_value = resp
            client.invoke(
                messages=[{"role": "user", "content": "x"}],
                tools=[],
                tool_choice="required",
                reasoning_effort="low",
                metrics_sink=_Sink(),
            )
        assert captured
        assert captured[0].reasoning_tokens == 33
