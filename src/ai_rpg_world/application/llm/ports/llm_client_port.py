"""ILLMClient — tool-use 付き LLM 呼び出しの抽象 Port。

Issue #470 Phase 1 cleanup A3: 旧 ``contracts/interfaces.py`` から本ファイルに
分離。``ports/`` 配下の他の completion port (``*CompletionPort``) と同じく
**外部 LLM API との境界** という責務。

他 port との違い: ``I*CompletionPort`` は「無ツール JSON 完了」(messages → dict)
専用だが、本 port は **tool_use 付き** で tool_call を返す。LLM agent ターン
本体 (= prompt builder → ILLMClient → tool_executor) で使われる中核 port。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ai_rpg_world.experiment.infrastructure.llm.llm_call_metrics import ToolChoice


class ILLMClient(ABC):
    """LLM 呼び出しクライアント。"""

    @abstractmethod
    def invoke(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
        tool_choice: ToolChoice = "required",
        *,
        metrics_sink: Any | None = None,
        reasoning_effort: str | None = None,
        prompt_capture_context: Any | None = None,
        call_phase: str = "one_step",
        session_id: str | None = None,
    ) -> dict[str, Any] | None:
        """
        LLM を呼び出し、選択された tool_call を返す。
        返り値例: {"name": "travel_to", "arguments": "{...}"}

        ``metrics_sink`` (``LlmCallMetricsSink``) が渡されたら、呼び出し完了時に
        ``LlmCallMetrics`` で記録する (実装側の任意)。実 LLM クライアントは
        wall_latency + token usage を埋め、stub 系は best-effort で実装する。

        ``reasoning_effort`` が渡されたら、その 1 呼び出しだけ reasoning (熟考) の
        予算段階を上書きする。``None`` なら既定のまま。
        stub 系は無視してよい。

        ``prompt_capture_context`` が渡されたら、実装側は実際に外部 LLM 境界へ渡した
        request と response を prompt dataset sink へ保存する。既定 ``None`` なら
        完全に無効。

        ``call_phase`` は prompt dataset / metrics / trace 上の区別用。通常の
        1段階ターンは ``one_step``、reason-first 2段階ターンでは
        ``assess_phase`` / ``action_phase`` を呼び出し側が指定する。

        ``session_id`` は外部ルーターが同じ会話を同じ接続先へ送るための識別子。
        prompt 本文へ混ぜず、対応する実装だけが送信値へ載せる。
        """
        pass


__all__ = ["ILLMClient", "ToolChoice"]
