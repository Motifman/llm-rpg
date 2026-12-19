from __future__ import annotations

import pytest

from ai_rpg_world.experiment.infrastructure.llm.litellm_client_settings import LiteLlmClientSettings


class TestLiteLlmClientSettings:
    """LiteLlmClientSettings.from_runtime_config が、profile の文字列から LLM の設定を読み、使えない値を断ることを保証する。"""

    def test_written_values_are_read(self) -> None:
        """10 の鍵をすべて書くと、前後の空白を除き、数に直した値になる。"""
        settings = LiteLlmClientSettings.from_runtime_config(
            {
                "LLM_MODEL": " some/model ",
                "OPENAI_API_BASE": "https://example.invalid/v1",
                "OPENROUTER_PROVIDER": "Some",
                "OPENROUTER_QUANTIZATION": "fp8",
                "LLM_REASONING_EFFORT": " LOW ",
                "LLM_MAX_OUTPUT_TOKENS": "4096",
                "LLM_REQUEST_TIMEOUT_SECONDS": "45",
                "LLM_WALL_TIME_CAP_SECONDS": "30.5",
                "LLM_RATE_LIMIT_RETRY_ATTEMPTS": "0",
                "LLM_RATE_LIMIT_RETRY_BASE_SLEEP": "0",
            }
        )

        assert settings == LiteLlmClientSettings(
            "some/model", "https://example.invalid/v1", "Some", "fp8", "low", 4096, 45.0, 30.5, 0, 0.0
        )

    @pytest.mark.parametrize("blank", [None, "", "  "])
    def test_blank_values_take_the_defaults(self, blank: str | None) -> None:
        """鍵を書かないか空白だけを書くと、minimal で考え、90 秒で時間切れ、3 回まで 2 秒からの間隔で呼び直し、ほかは指定なしになる。"""
        keys = ("LLM_MODEL", "LLM_MAX_OUTPUT_TOKENS", "LLM_REQUEST_TIMEOUT_SECONDS", "LLM_RATE_LIMIT_RETRY_ATTEMPTS")
        settings = LiteLlmClientSettings.from_runtime_config({} if blank is None else dict.fromkeys(keys, blank))

        assert settings == LiteLlmClientSettings(None, None, None, None, "minimal", None, 90.0, None, 3, 2.0)

    def test_empty_reasoning_effort_is_kept(self) -> None:
        """LLM_REASONING_EFFORT の空文字は、reasoning の欄を送らない指定として、既定に置き換えずに残す。"""
        assert LiteLlmClientSettings.from_runtime_config({"LLM_REASONING_EFFORT": ""}).reasoning_effort == ""

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("LLM_REASONING_EFFORT", "extreme"),
            ("LLM_MAX_OUTPUT_TOKENS", "0"),
            ("LLM_MAX_OUTPUT_TOKENS", "4.5"),
            ("LLM_REQUEST_TIMEOUT_SECONDS", "soon"),
            ("LLM_WALL_TIME_CAP_SECONDS", "0"),
            ("LLM_WALL_TIME_CAP_SECONDS", "soon"),
            ("LLM_RATE_LIMIT_RETRY_ATTEMPTS", "-1"),
            ("LLM_RATE_LIMIT_RETRY_BASE_SLEEP", "-0.5"),
        ],
    )
    def test_unusable_value_is_refused_by_its_key(self, key: str, value: str) -> None:
        """数でない値、範囲の外の値、知らない段階を書くと、鍵の名前を添えた ValueError で断る。"""
        with pytest.raises(ValueError, match=key):
            LiteLlmClientSettings.from_runtime_config({key: value})
