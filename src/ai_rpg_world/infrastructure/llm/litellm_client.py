from __future__ import annotations

from typing import final

from ai_rpg_world.application.llm.ports.llm_client_port import ILLMClient
from ai_rpg_world.application.llm.ports.short_term_memory_completion_ports import IShortTermMemorySummaryCompletionPort
from ai_rpg_world.experiment.infrastructure.llm import litellm_client


@final
class LiteLLMClient(litellm_client.LiteLLMClient, ILLMClient, IShortTermMemorySummaryCompletionPort):
    """中身を足さない。古い世界が、受け取った client を古い port の型で見分けるためにある。"""


__all__ = ["LiteLLMClient"]
