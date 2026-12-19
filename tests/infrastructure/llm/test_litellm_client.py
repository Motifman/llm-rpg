"""古い世界が受け取る LiteLLMClient は、experiment の LiteLLMClient に古い port の型を付けただけのものである (#2599)。"""

from __future__ import annotations

from ai_rpg_world.application.llm.ports.llm_client_port import ILLMClient
from ai_rpg_world.application.llm.ports.short_term_memory_completion_ports import IShortTermMemorySummaryCompletionPort
from ai_rpg_world.application.llm.wiring._llm_client_factory import create_llm_client_from_config
from ai_rpg_world.application.llm.wiring.resolved_runtime_config import ResolvedLlmRuntimeConfig
from ai_rpg_world.experiment.infrastructure.llm import litellm_client


class TestLiteLLMClientForTheOldWorld:
    """設定から組んだ client が、古い世界と新しい世界のどちらの型でも見分けられることを保証する。"""

    def test_client_from_config_fits_both_worlds(self) -> None:
        """LLM_CLIENT=litellm で組んだ client は、古い 2 つの port と experiment の LiteLLMClient のどれとしても扱える。"""
        client = create_llm_client_from_config(
            ResolvedLlmRuntimeConfig.for_tests(llm_client_kind="litellm", llm_api_key="sk-test-dummy")
        )

        assert isinstance(client, ILLMClient)
        assert isinstance(client, IShortTermMemorySummaryCompletionPort)
        assert isinstance(client, litellm_client.LiteLLMClient)
