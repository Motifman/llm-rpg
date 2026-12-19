"""古いコード (domain、application、infrastructure、presentation) を消しても新しい側が動くよう、使っていないことを見張る (#2599)。

見張るのは、古い 4 つ以外のすべて。新しく足したパッケージも、ここを直さずに見張りに入る。
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest
from tests.architecture.test_being_package_import_boundary import _imported_modules, _package_of

_SRC = Path(__file__).resolve().parents[2] / "src" / "ai_rpg_world"
_OLD = ("application", "domain", "infrastructure", "presentation")
_OLD_NAME = re.compile(rf"\bai_rpg_world\.({'|'.join(_OLD)})\b")


def _watched(root: Path) -> list[Path]:
    return [path for path in sorted(root.rglob("*.py")) if path.relative_to(root).parts[0] not in _OLD]


def _uses_of_old_packages(root: Path) -> list[str]:
    found: list[str] = []
    for path in _watched(root):
        names = _imported_modules(path, _package_of(path, root, "ai_rpg_world"))
        names += [
            node.value
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        found += [f"{path.relative_to(root)}: {name}" for name in names if _OLD_NAME.search(name)]
    return found


def test_new_packages_do_not_use_the_old_ones() -> None:
    """古い 4 つ以外のどのモジュールも、古いパッケージを import せず、モジュール名の文字列としても書かない。"""
    watched = {path.relative_to(_SRC).parts[0] for path in _watched(_SRC)}

    assert {"being", "eventing", "experiment", "game_world", "persistence", "play_session"} <= watched
    assert _uses_of_old_packages(_SRC) == []


def test_running_the_game_world_loads_no_old_module() -> None:
    """新しいプロセスで game_world_run を import しても、古いパッケージのモジュールは 1 つも読み込まれない。"""
    listing = (
        "import sys, ai_rpg_world.experiment.infrastructure.game_world_run\n"
        "print('loaded', *(n for n in sys.modules if n.startswith('ai_rpg_world.')))"
    )
    completed = subprocess.run([sys.executable, "-c", listing], capture_output=True, text=True, check=True)
    _, *loaded = completed.stdout.split()

    assert "ai_rpg_world.experiment.infrastructure.llm.litellm_client" in loaded
    assert [name for name in loaded if _OLD_NAME.search(name)] == []


@pytest.mark.parametrize(
    "source",
    [
        "from ai_rpg_world.application.llm.wiring import x\n",
        "import ai_rpg_world.domain.player\n",
        "from ai_rpg_world import infrastructure\n",
        "from ..presentation import app\n",
        "def f():\n    from ai_rpg_world.application import llm\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from ai_rpg_world.domain.player import x\n",
        'import importlib\nimportlib.import_module("ai_rpg_world.infrastructure.llm")\n',
        'import importlib\nimportlib.import_module(f"ai_rpg_world.domain.{1}")\n',
    ],
)
def test_use_of_an_old_package_is_reported(tmp_path: Path, source: str) -> None:
    """名前を知らない新しいパッケージが古いパッケージを使うと、絶対・相対・関数内・型検査用の import も、モジュール名の文字列も報告する。"""
    (tmp_path / "just_added").mkdir()
    (tmp_path / "just_added" / "module.py").write_text(source, encoding="utf-8")

    assert _uses_of_old_packages(tmp_path)


def test_layers_inside_a_new_package_are_not_reported(tmp_path: Path) -> None:
    """新しいパッケージの中の application や domain の層は、古いパッケージと取り違えない。"""
    (tmp_path / "just_added").mkdir()
    (tmp_path / "just_added" / "module.py").write_text(
        "from ai_rpg_world.game_world.domain import x\nfrom .application import y\n", encoding="utf-8"
    )

    assert _uses_of_old_packages(tmp_path) == []
