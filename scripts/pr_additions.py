"""PR が足した型・欄・メソッド・引数・条件分岐・例外の受け方・全シナリオに渡る文を挙げ、本文にその理由が書かれているかを見る (D2626)。

    python3 scripts/pr_additions.py list  [--base origin/main]                     本文に貼る欄のひな形を出す
    python3 scripts/pr_additions.py check [--base origin/main] --body-file <本文>   欄が埋まっているかを見る
    python3 scripts/pr_additions.py hook                                           Claude Code の PreToolUse から呼ぶ

理由の良し悪しは見ない。レビュー役が差分と照らして決める。
hook は uv の環境の外で動くので、標準ライブラリだけを使う。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shlex
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

_PACKAGES = tuple(f"src/ai_rpg_world/{name}" for name in ("game_world", "being", "play_session", "experiment"))
_SHARED_TEXTS = "data/scenarios/common"
_HEADING = "## 足したもの"
_KINDS_ASKED_AS_TYPES = ("型", "欄", "メソッド", "引数")
_KINDS = (*_KINDS_ASKED_AS_TYPES, "分岐", "例外", "文")
_RULE_QUESTIONS = ("決まりを 1 文で", "舞台の違うシナリオの場面")
_TYPE_QUESTIONS = (
    "試した書き方と、書けなかった理由",
    "舞台の違うシナリオの場面",
    "使うシナリオ (1 本だけなら、なぜ専用でないか)",
    "変えると世界で何が変わるか (見る試験の名前)",
)
_JAPANESE = re.compile(r"[ぁ-んァ-ヶ一-龠]")
_WRITTEN_ITEM = re.compile(rf"`((?:{'|'.join(_KINDS)}) [^`]+)`")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n(?:.*?\n)??[ \t]*\2[ \t]*(?=\n|\Z)", re.DOTALL)
_BLOCKED = 2


@dataclass
class _Found:
    """読んだファイルにあるもの。引っ越しを足したものに数えないよう、どのファイルにあるかは持たない。"""

    types: dict[str, list[str]] = field(default_factory=dict)
    fields: set[tuple[str, str]] = field(default_factory=set)
    methods: set[tuple[str, str]] = field(default_factory=set)
    arguments: dict[str, set[str]] = field(default_factory=dict)
    branches: Counter[str] = field(default_factory=Counter)
    branch_places: dict[str, list[str]] = field(default_factory=dict)
    handlers: Counter[tuple[str, str]] = field(default_factory=Counter)
    texts: Counter[str] = field(default_factory=Counter)

    def read_python(self, source: str) -> None:
        self._visit(ast.parse(source), owner="", function="")

    def read_yaml(self, source: str) -> None:
        for line in source.splitlines():
            if _JAPANESE.search(line) and not line.lstrip().startswith("#"):
                self.texts[line.strip()] += 1

    def _visit(self, node: ast.AST, owner: str, function: str) -> None:
        if isinstance(node, ast.ClassDef):
            owner = node.name
            declared = list(_declared_fields(node))
            self.types[owner] = declared
            self.fields.update((owner, written) for written in declared)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = f"{owner}.{node.name}" if owner else node.name
            self.arguments.setdefault(function, set()).update(_argument_names(node.args))
            if owner and not node.name.startswith("_"):
                self.methods.add((node.name, owner))
        elif isinstance(node, ast.ExceptHandler):
            self.handlers[(function, ast.unparse(node.type) if node.type else "すべて")] += 1
        elif (text := _text_of(node)) and _JAPANESE.search(text):
            self.texts[text] += 1
        for condition in _conditions(node):
            self.branches[condition] += 1
            self.branch_places.setdefault(condition, []).append(function)
        for child in ast.iter_child_nodes(node):
            if not _is_explanation(child) and not (isinstance(node, ast.JoinedStr) and isinstance(child, ast.Constant)):
                self._visit(child, owner, function)


def _declared_fields(node: ast.ClassDef) -> Iterator[str]:
    is_enum = any("Enum" in ast.unparse(base) for base in node.bases)
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign):
            yield f"{ast.unparse(statement.target)}: {ast.unparse(statement.annotation)}"
        elif is_enum and isinstance(statement, ast.Assign):
            yield ast.unparse(statement.targets[0])


def _conditions(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.If, ast.IfExp, ast.While)):
        written = ast.unparse(node.test)
        return [] if written == "TYPE_CHECKING" else [written]
    if isinstance(node, ast.comprehension):
        return [ast.unparse(condition) for condition in node.ifs]
    if isinstance(node, ast.match_case):
        return [f"case {ast.unparse(node.pattern)}"]
    if isinstance(node, ast.Return) and isinstance(node.value, (ast.Compare, ast.BoolOp, ast.UnaryOp)):
        return [f"return {ast.unparse(node.value)}"]
    return []


def _argument_names(arguments: ast.arguments) -> Iterator[str]:
    for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs, arguments.vararg, arguments.kwarg):
        if argument is not None and argument.arg not in ("self", "cls"):
            yield argument.arg


def _text_of(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(part.value) if isinstance(part, ast.Constant) else "{…}" for part in node.values)
    return ""


def _is_explanation(node: ast.AST) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)


def _additions(before: _Found, after: _Found) -> list[str]:
    added_types = {name for name in after.types.keys() - before.types.keys() if not name.endswith("Exception")}
    items = [f"型 {name}({', '.join(_names(after.types[name]))})" for name in sorted(added_types)]
    items += [
        f"欄 {owner}.{written}" for owner, written in sorted(after.fields - before.fields) if owner in before.types
    ]
    owners: dict[str, list[str]] = {}
    for method, owner in sorted(after.methods - before.methods):
        if owner in before.types:
            owners.setdefault(method, []).append(owner)
    items += [f"メソッド {method} ({', '.join(found)})" for method, found in owners.items()]
    for function in sorted(after.arguments.keys() & before.arguments.keys()):
        if added := sorted(after.arguments[function] - before.arguments[function]):
            items.append(f"引数 {function}({', '.join(added)})")
    by_function: dict[str, list[str]] = {}
    for condition in after.branches - before.branches:
        already = before.branch_places.get(condition, [])
        places = after.branch_places[condition]
        place = next((function for function in places if function not in already), places[0])
        by_function.setdefault(place, []).append(condition)
    items += [f"分岐 {function}: {' / '.join(sorted(found))}" for function, found in sorted(by_function.items())]
    items += [f"例外 {function}: except {caught}" for function, caught in sorted(after.handlers - before.handlers)]
    items += [f"文 {_shortened(text)}" for text in sorted(after.texts - before.texts)]
    return [_one_line(item) for item in items]


def _names(declared: list[str]) -> list[str]:
    return [written.split(":")[0] for written in declared]


def _one_line(item: str) -> str:
    return " ".join(item.replace("`", "'").split())


def _shortened(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= 60 else f"{flat[:60]}…"


def _git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repository), *arguments], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def additions_between(repository: Path, base: str, head: str = "HEAD") -> list[str]:
    root = Path(_git(repository, "rev-parse", "--show-toplevel").strip())
    fork = _git(root, "merge-base", base, head).strip()
    before, after = _Found(), _Found()
    for revision, found, deleted_side in ((fork, before, "A"), (head, after, "D")):
        # -z にしないと、git が日本語の名前を書き換えて、show で見つからない
        paths = _git(
            root, "diff", "--name-only", "-z", "--no-renames", f"--diff-filter={deleted_side.lower()}", fork, head,
            "--", *_PACKAGES, _SHARED_TEXTS,
        )  # fmt: skip
        for path in filter(None, paths.split("\0")):
            if path.endswith(".py"):
                found.read_python(_git(root, "show", f"{revision}:{path}"))
            elif path.startswith(_SHARED_TEXTS):
                found.read_yaml(_git(root, "show", f"{revision}:{path}"))
    return _additions(before, after)


def section_to_fill(items: list[str]) -> str:
    """理由を 1 度も考えずに通せないよう、答えは空のまま出す。"""
    lines = [_HEADING, "", "1 つの理由でまとめて言える項目だけを、同じ「項目:」に並べる。", ""]
    for group in (
        [item for item in items if _questions_for([item]) == _TYPE_QUESTIONS],
        [item for item in items if _questions_for([item]) == _RULE_QUESTIONS],
    ):
        if group:
            lines.append("- 項目: " + ", ".join(f"`{item}`" for item in group))
            lines += [f"  - {question}:" for question in _questions_for(group)]
    return "\n".join(lines)


def _questions_for(items: list[str]) -> tuple[str, ...]:
    return _TYPE_QUESTIONS if any(item.split()[0] in _KINDS_ASKED_AS_TYPES for item in items) else _RULE_QUESTIONS


def problems_in(body: str, items: list[str]) -> list[str]:
    entries = _entries(body)
    written = {_comparable(item): item for entry in entries for item in _WRITTEN_ITEM.findall(entry)}
    needed = {_comparable(item): item for item in items}
    problems = [f"本文に無い: `{item}`" for key, item in needed.items() if key not in written]
    problems += [
        f"今の差分に無い (消すか、今の形に直す): `{item}`" for key, item in written.items() if key not in needed
    ]
    for entry in entries:
        about = _WRITTEN_ITEM.findall(entry)
        if about:
            problems += [f"答えが空: 「{q}」 (`{about[0]}`)" for q in _questions_for(about) if not _answer(entry, q)]
    return problems


def _entries(body: str) -> list[str]:
    text = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.DOTALL)
    section = re.search(rf"^{_HEADING}[ \t]*$(.*?)(?=^## |\Z)", text, flags=re.DOTALL | re.MULTILINE)
    return re.split(r"^(?=- 項目:)", section.group(1), flags=re.MULTILINE) if section else []


def _answer(entry: str, question: str) -> str:
    found = re.search(rf"^ +- {re.escape(question)}:(.*?)(?=^ {{0,3}}- |\Z)", entry, flags=re.DOTALL | re.MULTILINE)
    return found.group(1).strip() if found else ""


def _comparable(item: str) -> str:
    # ast.unparse の引用符の選び方は Python の版で違うので、手元と CI で食い違わないよう外して比べる
    return re.sub(r"[\s'\"\\]", "", item)


def _report(problems: list[str], items: list[str]) -> str:
    return "\n".join(
        [
            "PR の本文の「足したもの」が、今の差分と合っていません (docs/design_decisions/D2626.md)。",
            *(f"- {problem}" for problem in problems),
            "",
            _form(items),
        ]
    )


def _form(items: list[str]) -> str:
    return f"本文に貼る欄:\n\n{section_to_fill(items)}" if items else "足したものは無いので、欄ごと消してください。"


def _hook(payload: dict) -> int:
    command, directory = payload["tool_input"]["command"], Path(payload["cwd"])
    # ヒアドキュメントの中の文に「gh pr create」や引用符があっても、コマンドと取り違えないよう外す
    command = _HEREDOC.sub(r"<< \3", command)
    try:
        words = shlex.split(command)
    except ValueError:
        # "$(printf "it's")" のような入れ子の引用符は切り分けられない。本文は読めないが、止めるかどうかは決められる
        words = command.split()
    starts = [i for i in range(len(words)) if words[i : i + 3] == ["gh", "pr", "create"]]
    if not starts:
        return 0
    for word, following in pairwise(words[: starts[0]]):
        if word == "cd":
            directory = directory / following.rstrip(";")
    options = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    options.add_argument("--base", "-B", default="main")
    options.add_argument("--body", "-b")
    options.add_argument("--body-file", "-F", type=directory.joinpath)
    options.add_argument("--repo", "-R")
    options.add_argument("--head", "-H")
    given, _ = options.parse_known_args(words[starts[0] + 3 :])
    if given.repo or given.head:
        return 0
    items = additions_between(directory, f"origin/{given.base}")
    body = _readable_body(given.body, given.body_file)
    if body is None:
        blocked = items and (
            "hook が本文を読めないので、ファイルに書いて --body-file に絶対パスで渡してください"
            f" (変数や ~ は使わない)。\n\n{_form(items)}"
        )
    else:
        problems = problems_in(body, items)
        blocked = problems and _report(problems, items)
    if not blocked:
        return 0
    print(
        f"{blocked}\n\n止めたコマンドは丸ごと動いていません。gh pr create は単独で実行してください。", file=sys.stderr
    )
    return _BLOCKED


def _readable_body(written: str | None, file: Path | None) -> str | None:
    """hook に見えるのは shell が展開する前の文字なので、展開の要る本文は読めない。"""
    if file is not None:
        return file.read_text(encoding="utf-8") if file.is_file() else None
    return None if written is None or "$" in written else written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("list", "check", "hook"))
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--body-file", type=Path)
    given = parser.parse_args()
    if given.action == "hook":
        return _hook(json.load(sys.stdin))
    items = additions_between(Path.cwd(), given.base)
    if given.action == "list":
        print(section_to_fill(items) if items else "足したものはありません。本文に欄は要りません。")
        return 0
    if given.body_file is None:
        parser.error("check には --body-file が要ります")
    problems = problems_in(given.body_file.read_text(encoding="utf-8"), items)
    print(_report(problems, items) if problems else "足したものは、全部本文にあります。")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
