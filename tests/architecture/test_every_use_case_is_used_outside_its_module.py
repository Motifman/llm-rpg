from __future__ import annotations

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_PACKAGE = _SRC / "ai_rpg_world"
_APPLICATION_ROOTS = (
    _PACKAGE / "game_world" / "application",
    _PACKAGE / "being" / "application",
    _PACKAGE / "play_session" / "application",
)
_UNUSED_USE_CASES_ALLOWED: frozenset[str] = frozenset()


@cache
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _use_cases_in(path: Path) -> set[str]:
    classes = {node.name for node in _tree(path).body if isinstance(node, ast.ClassDef)}
    return {name for name in classes if f"{name}Command" in classes}


def _use_cases() -> dict[str, Path]:
    return {
        name: path for root in _APPLICATION_ROOTS for path in sorted(root.rglob("*.py")) for name in _use_cases_in(path)
    }


def _names_in_code(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.alias):
            yield node.name.rsplit(".", 1)[-1]


@cache
def _names_used_in(path: Path) -> frozenset[str]:
    return frozenset(_names_in_code(_tree(path)))


def _used_outside(name: str, own_module: Path) -> bool:
    return any(name in _names_used_in(path) for path in _SRC.rglob("*.py") if path != own_module)


class TestEveryUseCaseIsUsedOutsideItsModule:
    """game_world・being・play_session の application で、同じファイルに X と XCommand があるユースケース X が、src の自分のモジュールの外のコードから名前で使われていることを保証する。"""

    def test_every_use_case_is_named_in_code_outside_its_module(self) -> None:
        """どのユースケースも、src の自分のモジュール以外のファイルのコード (import・呼び出し・型の注記) に名前が出る。名前が文字列やコメントの中にしか無いものは、使われていないとみなして落とす。試験から呼ぶだけのユースケースも落ちる。"""
        unused = {
            f"{name} ({path.relative_to(_SRC)})"
            for name, path in _use_cases().items()
            if not _used_outside(name, path) and name not in _UNUSED_USE_CASES_ALLOWED
        }

        assert unused == set()

    def test_use_cases_are_found_in_every_application_package(self) -> None:
        """数え上げは空振りしない。game_world の AcceptWorldTimePassage、being の EndBeingTurn、play_session の PlayRounds が、それぞれユースケースとして見つかる。"""
        assert {"AcceptWorldTimePassage", "EndBeingTurn", "PlayRounds"} <= set(_use_cases())

    def test_names_in_strings_and_comments_are_not_counted_as_uses(self) -> None:
        """名前の拾い方は、コードに出た名前 (import の名前・変数・属性) だけを拾い、文字列とコメントの中の名前は拾わない。"""
        tree = ast.parse(
            "from a.b import Imported\n"
            "# CommentOnly\n"
            "x = 'StringOnly'\n"
            "def f(arg: Annotated) -> None:\n"
            "    module.Attribute()\n"
            "    Called()\n"
        )

        names = set(_names_in_code(tree))

        assert {"Imported", "Annotated", "Attribute", "Called"} <= names
        assert names.isdisjoint({"CommentOnly", "StringOnly"})
