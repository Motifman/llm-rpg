"""DefaultPromptBuilder が、プロンプトの区画を自分で並べず Being の作業記憶から組むことを保証する (#1630)。"""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_prompt_builder_composes_from_the_working_memory() -> None:
    """DefaultPromptBuilder は区画を自分で並べず、Being の作業記憶から文を組む (#1630)。"""
    prompt_builder = _read(_REPO_ROOT / "src/ai_rpg_world/application/llm/services/prompt_builder.py")
    assert "CurrentWorkingMemory" in prompt_builder
    assert "message_text(memory)" in prompt_builder
    assert not (_REPO_ROOT / "src/ai_rpg_world/application/llm/services/context_format_strategy.py").exists()
