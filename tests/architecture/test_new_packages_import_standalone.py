"""新しい側のどのモジュールも、ほかを先に読み込まずに import できることを見張る (#2688)。

import が輪になっていても、全部の試験を回すと読み込みの順がそろって通る。1 つのフォルダだけを回した人の手元で、
試験が 1 件も走らなくなる (#1018)。
輪に入っていないモジュールは、この形では落ちない。だから輪は全モジュールの構文木から探し、別のプロセスで
import するのは輪に入るものだけにする。全モジュールを import すると、CPU で約 1 分かかる。
"""

from __future__ import annotations

import ast
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.architecture.test_being_package_import_boundary import _package_of, _resolve_from

_SRC = Path(__file__).resolve().parents[2] / "src"
_OLD = ("application", "domain", "infrastructure")


def _modules(source: Path, *, skipping: tuple[str, ...] = ()) -> dict[str, Path]:
    return {
        ".".join(path.relative_to(source).with_suffix("").parts).removesuffix(".__init__"): path
        for path in sorted(source.rglob("*.py"))
        if path.relative_to(source).parts[1] not in skipping
    }


def _is_type_checking(statement: ast.If) -> bool:
    return ast.unparse(statement.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING")


def _statements_run_on_loading(node: ast.AST) -> Iterator[ast.AST]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(child, ast.If) and _is_type_checking(child):
            for statement in child.orelse:
                yield statement
                yield from _statements_run_on_loading(statement)
            continue
        yield child
        yield from _statements_run_on_loading(child)


def _names_imported_on_loading(path: Path, source: Path) -> list[str]:
    names: list[str] = []
    for node in _statements_run_on_loading(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            top = path.relative_to(source).parts[0]
            base = _resolve_from(node, _package_of(path, source / top, top))
            names += [f"{base}.{alias.name}" for alias in node.names]
    return names


def _loaded_by(module: str, modules: dict[str, Path], source: Path) -> set[str]:
    """親のパッケージは、その名前を直に使うときだけ数える。子を読み込む前に、いつも済んでいるため。"""
    loaded: set[str] = set()
    for name in _names_imported_on_loading(modules[module], source):
        parts = name.split(".")
        found = [prefix for i in range(len(parts), 0, -1) if (prefix := ".".join(parts[:i])) in modules]
        loaded.update(found[:1])
        loaded.update(prefix for prefix in found[1:] if not module.startswith(f"{prefix}."))
    return loaded - {module}


def _modules_in_import_cycles(modules: dict[str, Path], source: Path) -> list[str]:
    loads = {module: _loaded_by(module, modules, source) for module in modules}

    def reaches_itself(module: str) -> bool:
        seen: set[str] = set()
        waiting = list(loads[module])
        while waiting:
            loaded = waiting.pop()
            if loaded not in seen:
                seen.add(loaded)
                waiting += loads[loaded]
        return module in seen

    return [module for module in modules if reaches_itself(module)]


def _failures_when_imported_alone(modules: list[str], source: Path) -> dict[str, str]:
    failures: dict[str, str] = {}
    for module in modules:
        code = f"import sys; sys.path.insert(0, {str(source)!r}); import {module}"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        if done.returncode != 0:
            failures[module] = done.stderr.strip().splitlines()[-1]
    return failures


def _write(source: Path, files: dict[str, str]) -> dict[str, Path]:
    for name, text in {"sample/__init__.py": "", **files}.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return _modules(source)


def test_new_modules_in_import_cycles_can_be_imported_first() -> None:
    """新しい側のモジュールのうち import の輪に入るものは、どれも、ほかを先に読み込まない別のプロセスで import できる。"""
    modules = _modules(_SRC, skipping=_OLD)

    assert {"being", "eventing", "experiment", "game_world", "persistence", "play_session"} <= {
        module.split(".")[1] for module in modules if "." in module
    }
    assert _failures_when_imported_alone(_modules_in_import_cycles(modules, _SRC), _SRC) == {}


@pytest.mark.parametrize(
    "back",
    [
        "from sample.first import FIRST\n",
        "from .first import FIRST\n",
        "class Holder:\n    from sample.first import FIRST\n",
    ],
)
def test_cycle_that_breaks_loading_is_reported(tmp_path: Path, back: str) -> None:
    """2 つのモジュールが互いの名前を読み込み時に使うと、どちらも輪に入り、単独の import に失敗したものが理由つきで報告される。"""
    modules = _write(
        tmp_path,
        {
            "sample/first.py": "from sample.second import SECOND\nFIRST = 1\n",
            "sample/second.py": f"{back}SECOND = 2\n",
        },
    )

    in_cycles = _modules_in_import_cycles(modules, tmp_path)

    assert in_cycles == ["sample.first", "sample.second"]
    assert "ImportError" in _failures_when_imported_alone(in_cycles, tmp_path)["sample.first"]


def test_cycle_through_a_package_that_exports_its_modules_is_reported(tmp_path: Path) -> None:
    """パッケージの入口がモジュールの名前を並べ、そのモジュールが入口から別の名前を使うと、輪として報告される。"""
    modules = _write(
        tmp_path,
        {
            "sample/tools/__init__.py": "from sample.tools.saw import SAW\nHAMMER = 1\n",
            "sample/tools/saw.py": "from sample.tools import HAMMER\nSAW = HAMMER\n",
        },
    )

    in_cycles = _modules_in_import_cycles(modules, tmp_path)

    assert in_cycles == ["sample.tools", "sample.tools.saw"]
    assert set(_failures_when_imported_alone(in_cycles, tmp_path)) == set(in_cycles)


@pytest.mark.parametrize(
    "back",
    [
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from sample.first import FIRST\n",
        "def later():\n    from sample.first import FIRST\n    return FIRST\n",
    ],
)
def test_import_that_does_not_run_on_loading_makes_no_cycle(tmp_path: Path, back: str) -> None:
    """型検査のときだけの import と、関数を呼んだときに走る import は、読み込みの輪を作らない。"""
    modules = _write(
        tmp_path,
        {
            "sample/first.py": "from sample.second import SECOND\nFIRST = 1\n",
            "sample/second.py": f"{back}SECOND = 2\n",
        },
    )

    assert _modules_in_import_cycles(modules, tmp_path) == []
