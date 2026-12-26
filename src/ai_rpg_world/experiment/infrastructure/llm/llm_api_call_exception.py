from __future__ import annotations

from typing import final

PAYMENT_REQUIRED = "LLM_PAYMENT_REQUIRED"


@final
class LlmApiCallException(Exception):
    def __init__(
        self, message: str, error_code: str = "LLM_API_CALL_FAILED", cause: BaseException | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.cause = cause

    @property
    def refused_for_payment(self) -> bool:
        return self.error_code == PAYMENT_REQUIRED


__all__ = ["PAYMENT_REQUIRED", "LlmApiCallException"]
