from __future__ import annotations

import json
import logging
import traceback
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from ai_rpg_world.being.application.choose_action import ActionChoosingCallFailed
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCallContext,
    PromptDatasetCaptureSink,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import PromptCapture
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
        ],
    )
    def test_value_disappears_in_every_way_of_writing(self, written: str, value: str) -> None:
        """Bearer、Authorization、api_key、JSON の中 (引用符を打ち消した形も)、引用符つき、URL の引数、改行の前後のどの形でも、値は残らず、伏せた印が入る。"""
        masked = mask_secrets(written.format(value))

        assert value not in masked
        assert MASKED in masked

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

    def test_masking_twice_changes_nothing(self) -> None:
        """伏せた文をもう 1 度通しても、変わらない。"""
        once = mask_secrets(f'{{"Authorization": "Bearer {_FAKE_SK}"}}')

        assert mask_secrets(once) == once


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
        ],
    )
    def test_text_without_a_key_is_unchanged(self, text: str) -> None:
        """英語の普通の文、似た綴りの語、設定名だけの文、数の欄、日本語の文は、そのまま返る。"""
        assert mask_secrets(text) == text

    def test_prompts_of_every_scenario_file_are_unchanged(self) -> None:
        """data/scenarios の新しい世界のシナリオの文は、1 文字も変わらない。"""
        files = sorted((Path(__file__).parents[3] / "data" / "scenarios").rglob("*.yaml"))

        assert files
        assert [f.name for f in files if mask_secrets(text := f.read_text(encoding="utf-8")) != text] == []

    @pytest.mark.parametrize("piece", ["a_", "api_key", "bearer ", "\\n"])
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


def _provider_error() -> Exception:
    return RuntimeError(f"rejected {_FAKE_LETTERS} / Authorization: Bearer {_FAKE_SK}")


def _client() -> LiteLLMClient:
    return LiteLLMClient(model="openai/gpt-5-mini", api_key=_FAKE_LETTERS, aux_call_sink=_AuxCallsKept())


class TestFailedCallLeavesNoKey:
    """接続先の例外の文にキーが入っていても、LiteLLMClient の失敗の記録・ログ・例外の表示に残らないことを保証する。"""

    def test_choosing_action_leaves_no_key_in_the_record_the_log_or_the_exception(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """行動を選ぶ呼び出しが落ちると、calls.jsonl の行、ログ、上に出る例外を元の例外までたどった表示のどれにも、送ったキーと文の中のキーが無い。"""
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="t", run_metadata={})
        context = PromptDatasetCallContext(
            llm_call_id="c", run_id="t", world_id=None, being_id="b", player_id=1, persona_id="p",
            character_name="ゲン", turn_index=1,
        )  # fmt: skip

        with patch(_LITELLM, side_effect=_provider_error()), pytest.raises(ActionChoosingCallFailed) as raised:
            _client().choose_action(
                [{"role": "user", "content": "x"}],
                [],
                reasoning_off=False,
                prompt_capture_context=PromptCapture(sink, context),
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


def _assert_no_key(written: str, caplog: pytest.LogCaptureFixture, raised: Any) -> None:
    logged = "\n".join(logging.Formatter().format(record) for record in caplog.records)
    shown = "".join(traceback.format_exception(raised.type, raised.value, raised.tb))
    assert "RuntimeError" in logged and MASKED in logged and MASKED in shown
    for place in (written, logged, shown):
        assert _FAKE_SK not in place
        assert _FAKE_LETTERS not in place
