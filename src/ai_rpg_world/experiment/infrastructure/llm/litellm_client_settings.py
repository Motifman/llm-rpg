from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import final

from ai_rpg_world.experiment.infrastructure.secret_masking import mask_secrets

LITELLM_CLIENT_SETTING_KEYS = frozenset(
    {
        "LLM_MODEL",
        "OPENAI_API_BASE",
        "OPENROUTER_PROVIDER",
        "OPENROUTER_QUANTIZATION",
        "LLM_REASONING_EFFORT",
        "LLM_MAX_OUTPUT_TOKENS",
        "LLM_REQUEST_TIMEOUT_SECONDS",
        "LLM_WALL_TIME_CAP_SECONDS",
        "LLM_RATE_LIMIT_RETRY_ATTEMPTS",
        "LLM_RATE_LIMIT_RETRY_BASE_SLEEP",
    }
)
# 空文字は、reasoning の欄を何も送らないことを表す
VALID_REASONING_EFFORTS = frozenset({"", "none", "minimal", "low", "medium", "high", "xhigh"})


@final
@dataclass(frozen=True)
class LiteLlmClientSettings:
    model: str | None = None
    api_base: str | None = None
    openrouter_provider: str | None = None
    openrouter_quantization: str | None = None
    # 書き忘れた run だけが考えずに走るのを避けるため、none にしない (#1631)
    reasoning_effort: str = "minimal"
    max_output_tokens: int | None = None
    request_timeout_seconds: float = 90.0
    wall_time_cap_seconds: float | None = None
    rate_limit_retry_attempts: int = 3
    rate_limit_retry_base_sleep: float = 2.0

    @classmethod
    def from_runtime_config(cls, values: Mapping[str, str]) -> LiteLlmClientSettings:
        timeout = _seconds(values, "LLM_REQUEST_TIMEOUT_SECONDS")
        effort = _reasoning_effort(values)
        max_output_tokens = _whole_number(values, "LLM_MAX_OUTPUT_TOKENS", at_least=1)
        wall_time_cap = _number(values, "LLM_WALL_TIME_CAP_SECONDS")
        if wall_time_cap is not None and wall_time_cap <= 0:
            raise ValueError(f"LLM_WALL_TIME_CAP_SECONDS={wall_time_cap} must be greater than 0")
        attempts = _whole_number(values, "LLM_RATE_LIMIT_RETRY_ATTEMPTS", at_least=0)
        base_sleep = _number(values, "LLM_RATE_LIMIT_RETRY_BASE_SLEEP")
        if base_sleep is not None and base_sleep < 0:
            raise ValueError(f"LLM_RATE_LIMIT_RETRY_BASE_SLEEP={base_sleep} must be 0 or greater")
        return cls(
            model=_text(values, "LLM_MODEL"),
            api_base=_api_base(values),
            openrouter_provider=_text(values, "OPENROUTER_PROVIDER"),
            openrouter_quantization=_text(values, "OPENROUTER_QUANTIZATION"),
            reasoning_effort=cls.reasoning_effort if effort is None else effort,
            max_output_tokens=max_output_tokens,
            request_timeout_seconds=cls.request_timeout_seconds if timeout is None else timeout,
            wall_time_cap_seconds=wall_time_cap,
            rate_limit_retry_attempts=cls.rate_limit_retry_attempts if attempts is None else attempts,
            rate_limit_retry_base_sleep=cls.rate_limit_retry_base_sleep if base_sleep is None else base_sleep,
        )


def _text(values: Mapping[str, str], key: str) -> str | None:
    return (values.get(key) or "").strip() or None


def _api_base(values: Mapping[str, str]) -> str | None:
    url = _text(values, "OPENAI_API_BASE")
    if url is not None and ("@" in url or mask_secrets(url) != url):
        # 設定は run_start と manifest にそのまま残る。断る文も画面とログに残るので、値を書かない
        raise ValueError(
            "OPENAI_API_BASE must not contain a user name, a password or a key. Pass the key as OPENAI_API_KEY"
        )
    return url


def _seconds(values: Mapping[str, str], key: str) -> float | None:
    raw = _text(values, key)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{key}={raw!r} must be a number (seconds)") from None


def _number(values: Mapping[str, str], key: str) -> float | None:
    raw = _text(values, key)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError as error:
        raise ValueError(f"{key}={raw!r} is not a number") from error


def _whole_number(values: Mapping[str, str], key: str, *, at_least: int) -> int | None:
    raw = _text(values, key)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{key}={raw!r} is not an integer") from error
    if value < at_least:
        raise ValueError(f"{key}={value} must be {at_least} or greater")
    return value


def _reasoning_effort(values: Mapping[str, str]) -> str | None:
    raw = values.get("LLM_REASONING_EFFORT")
    if raw is None:
        return None
    effort = raw.strip().lower()
    if effort not in VALID_REASONING_EFFORTS:
        raise ValueError(f"LLM_REASONING_EFFORT={raw!r} is not recognized. valid: {sorted(VALID_REASONING_EFFORTS)}")
    return effort
