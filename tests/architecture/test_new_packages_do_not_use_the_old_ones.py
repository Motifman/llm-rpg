"""古いコード (domain、application、infrastructure、presentation) を消しても新しい側が動くよう、使っていないことを見張る (#2599)。

見張るのは、古い 4 つ以外のすべて。新しく足したパッケージも、ここを直さずに見張りに入る。
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from tests.architecture.test_being_package_import_boundary import _imported_modules, _package_of

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src" / "ai_rpg_world"
_GAME_WORLD_SCRIPTS = ("run_game_world_experiment.py", "experiment_run_records.py")
_OLD = ("application", "domain", "infrastructure", "presentation")
_OLD_NAME = re.compile(rf"\bai_rpg_world\.({'|'.join(_OLD)})\b")


def _watched(root: Path) -> list[Path]:
    return [path for path in sorted(root.rglob("*.py")) if path.relative_to(root).parts[0] not in _OLD]


def _old_names_in(path: Path, package: str) -> list[str]:
    names = _imported_modules(path, package)
    names += [
        node.value
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    return [f"{path.name}: {name}" for name in names if _OLD_NAME.search(name)]


def _uses_of_old_packages(root: Path) -> list[str]:
    return [
        f"{path.relative_to(root).parent}/{use}"
        for path in _watched(root)
        for use in _old_names_in(path, _package_of(path, root, "ai_rpg_world"))
    ]


def test_new_packages_do_not_use_the_old_ones() -> None:
    """古い 4 つ以外のどのモジュールも、古いパッケージを import せず、モジュール名の文字列としても書かない。"""
    watched = {path.relative_to(_SRC).parts[0] for path in _watched(_SRC)}

    assert {"being", "eventing", "experiment", "game_world", "persistence", "play_session"} <= watched
    assert _uses_of_old_packages(_SRC) == []


@pytest.mark.parametrize("name", _GAME_WORLD_SCRIPTS)
def test_game_world_scripts_do_not_use_the_old_packages(name: str) -> None:
    """新しい世界の run を回すスクリプトは、失敗したときだけ通る所も含めて、古いパッケージを使わない。"""
    assert _old_names_in(_REPO_ROOT / "scripts" / name, "scripts") == []


# litellm の読み込みだけで所要時間の半分以上を占め、読み込みのたびに外へ通信もする。外のライブラリは古いパッケージを
# 読み込まないので、空のモジュールに差し替えても見張りは緩まない。
_PLAY_FROM_THE_ENTRANCES = """
import sys
import types

litellm = types.ModuleType("litellm")
for name in ("AuthenticationError", "InternalServerError", "RateLimitError", "ServiceUnavailableError"):
    setattr(litellm, name, type(name, (Exception,), {}))
sys.modules["litellm"] = litellm

from scripts import fuzz_scenario_with_random_agents, run_scenario_experiment

config, out, scenario = sys.argv[1:]
run = ["--experiment-config", config, "--max-world-ticks", "1", "--out"]
assert run_scenario_experiment.main([*run, out + "/stopped"]) == 0
assert run_scenario_experiment.main([*run, out + "/resumed", "--resume-from", out + "/stopped"]) == 0
fuzz_scenario_with_random_agents.main(["--scenario", scenario, "--seeds", "0", "--ticks", "1"])
print("loaded", *(name for name in sys.modules if name.startswith("ai_rpg_world.")))
"""


def test_game_world_played_from_the_entrances_loads_no_old_module(tmp_path: Path) -> None:
    """make experiment と make fuzz-scenario の入口から、新しい世界の run を回し、止めた run を続きから回し、fuzz を回し終えても、古いパッケージのモジュールは 1 つも読み込まれない。"""
    profile = json.loads((_REPO_ROOT / "data/experiment_profiles/smoke_stub_game_world.json").read_text("utf-8"))
    profile["runtime_config"]["PLAY_STOP_AT_ROUND_LIMIT"] = "interrupt"
    config = tmp_path / "experiment.json"
    config.write_text(json.dumps(profile), encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, "-c", _PLAY_FROM_THE_ENTRANCES, str(config), str(tmp_path), profile["scenario"]],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    _, *loaded = completed.stdout.splitlines()[-1].split()

    assert "ai_rpg_world.experiment.infrastructure.game_world_run" in loaded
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
