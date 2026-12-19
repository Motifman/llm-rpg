from __future__ import annotations

from typing import Any

TRUNCATED_FINISH_REASON = "length"
RETRY_REASONING_EFFORT = "none"
_REASONING_OFF = frozenset({"", "none"})


class CallOutcomeWatch:
    """``inner`` が None でも覚える。呼び直すかの判断を、記録先の有無に左右させないため。"""

    def __init__(self, inner: Any | None) -> None:
        self._inner = inner
        self.finish_reason: str | None = None
        self.reasoning_effort: str | None = None

    def record(self, metrics: Any) -> None:
        self.finish_reason = getattr(metrics, "finish_reason", None)
        self.reasoning_effort = getattr(metrics, "reasoning_effort", None)
        if self._inner is not None:
            self._inner.record(metrics)

    @property
    def cut_off_while_reasoning(self) -> bool:
        return self.finish_reason == TRUNCATED_FINISH_REASON and (self.reasoning_effort or "") not in _REASONING_OFF


__all__ = ["RETRY_REASONING_EFFORT", "CallOutcomeWatch"]
