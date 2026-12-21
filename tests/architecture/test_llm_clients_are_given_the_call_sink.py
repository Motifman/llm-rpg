"""src の中で LLM クライアントと Jev を組む箇所が、補助の呼び出しの記録先を渡し忘れないことを保証する (#1617)。"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_FACTORIES = frozenset(
    {
        "create_llm_client_from_config",
        "create_typed_judgment_port_from_config",
        "LiteLLMClient",
        "from_settings",
    }
)


class TestEveryProductionClientIsGivenTheSink:
    """src の中で LLM クライアントと Jev を組む箇所が、記録先を渡し忘れていないことを保証する。"""

    def test_every_factory_call_in_src_passes_aux_call_sink(self) -> None:
        """src 配下で LiteLLMClient を直接か from_settings で組む所と、create_llm_client_from_config / create_typed_judgment_port_from_config の呼び出しは、すべて aux_call_sink= を渡す。"""
        calls: list[str] = []
        missing: list[str] = []
        for path in sorted((_REPO / "src").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name not in _FACTORIES:
                    continue
                where = f"{path.relative_to(_REPO)}:{node.lineno}"
                calls.append(where)
                if not any(k.arg == "aux_call_sink" for k in node.keywords):
                    missing.append(where)

        assert len(calls) >= 2
        assert missing == []
