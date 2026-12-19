"""新しい世界のコードが、日本語の文字を見て分岐しないよう見張る (#2585)。

「棄権」と書かれたか、のように文字で分けると、特定のシナリオの語が決まりの条件に入る。
構文木で次の形を見つけたら落とす。

- 比較 (== / != / in / not in など) のどちらかの側に、日本語の文字がある
- match の case に、日本語の文字がある
- startswith・find・re.search など、文字列の中を探す呼び出しの、受け手か引数に日本語の文字がある
- split・partition・removeprefix など、文字列を切る呼び出しの引数に日本語の文字がある

文字を同じモジュールの定数に入れてから使う形と、語の並びを for や内包表記で回して使う形も追う。
モジュールの直下の代入と、クラスの直下の大文字の名前を定数とみなす。
日本語の文字は、ひらがな・カタカナ・漢字。「。」や「：」のような記号だけの文字列は、どのシナリオの語でもないので数えない。

見ないもの (PR の欄とレビューで補う):

- 別の型を通る形 (`wording.abstain().text`、`DisplayName("棄権")` のように大文字で始まる呼び出しに入れた文字、Enum の値)
- ほかのモジュールから import した定数、関数の中の変数・引数の既定値に入れた文字、`_A, _B = ...` とまとめて入れた定数
- 自分で作った関数に渡して分ける形 (`mentions(given, "棄権")`)、集合の演算 (`words & given`、`isdisjoint`)
- 辞書を引いて分ける形 (`{"棄権": f}[given]`、`table.get("棄権")`) と、辞書の値に入れた文字
- 日本語の文字を含まない、シナリオ都合の分岐

許可の一覧 (`_ALLOWED`) に足してよいのは、どのシナリオにも同じに掛かる決まりだと言えて、ユーザーの確認を得たものだけ。
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SOURCE_ROOT = _REPO_ROOT / "src/ai_rpg_world"
_WATCHED_PACKAGES = ("game_world", "being", "play_session")

_JAPANESE_LETTER = re.compile("[\u3041-\u3096\u30a1-\u30fa\u31f0-\u31ff\uff66-\uff9d\u3400-\u4dbf\u4e00-\u9fff]")

_TEXT_SEARCHES = frozenset(
    {"startswith", "endswith", "find", "rfind", "index", "rindex", "count"}
    | {"search", "match", "fullmatch", "findall", "finditer", "compile"}
)
_TEXT_CUTS = frozenset({"split", "rsplit", "partition", "rpartition", "removeprefix", "removesuffix"})


@dataclass(frozen=True)
class _Branch:
    path: str
    line: int
    text: str
    source: str

    def explained(self) -> str:
        return f"{self.path}:{self.line}: {self.text!r} で分けている: {self.source}"


@dataclass(frozen=True)
class _AllowedBranch:
    path: str
    source: str
    reason: str

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError(f"allowed branch in {self.path} ({self.source!r}) has no reason")

    def covers(self, branch: _Branch) -> bool:
        return (branch.path, branch.source) == (self.path, self.source)


_ALLOWED = (
    _AllowedBranch(
        "game_world/domain/condition/failure_texts.py",
        "if not text.strip().endswith(_PAST_EVENT_ENDING):",
        "作者の書いた断りの文が過去形かを、読み込むときに確かめる。どのシナリオにも同じに掛かる (D2351)",
    ),
)


@dataclass(frozen=True)
class _ClassConstants:
    values: Mapping[str, ast.expr]
    bases: tuple[str, ...]


@dataclass(frozen=True)
class _Scope:
    names: Mapping[str, ast.expr]
    classes: Mapping[str, _ClassConstants]
    inside_class: str = ""

    @classmethod
    def of_module(cls, tree: ast.Module) -> _Scope:
        classes = {
            node.name: _ClassConstants(
                {name: value for name, value in _assigned_in(node.body) if name.isupper()},
                tuple(_last_name(base) for base in node.bases),
            )
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and not _is_enum(node)
        }
        return cls(dict(_assigned_in(tree.body)), classes)

    def taking_from(self, target: ast.expr, taken_from: ast.expr) -> _Scope:
        if not isinstance(target, ast.Name):
            return self
        return replace(self, names={**self.names, target.id: taken_from})

    def value_of(self, node: ast.expr) -> ast.expr | None:
        if isinstance(node, ast.Name):
            return self.names.get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            owner = self.inside_class if node.value.id in ("self", "cls") else node.value.id
            return self._class_value(owner, node.attr)
        return None

    def _class_value(self, owner: str, name: str) -> ast.expr | None:
        if owner not in self.classes:
            return None
        found = self.classes[owner].values.get(name)
        inherited = (self._class_value(base, name) for base in self.classes[owner].bases if base != owner)
        return found or next((value for value in inherited if value), None)


def _nodes_with_scope(node: ast.AST, scope: _Scope) -> Iterator[tuple[ast.AST, _Scope]]:
    yield node, scope
    if isinstance(node, ast.ClassDef):
        scope = replace(scope, inside_class=node.name)
    elif isinstance(node, ast.For):
        scope = scope.taking_from(node.target, node.iter)
    elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        for generator in node.generators:
            scope = scope.taking_from(generator.target, generator.iter)
    for child in ast.iter_child_nodes(node):
        yield from _nodes_with_scope(child, scope)


def _assigned_in(body: list[ast.stmt]) -> Iterator[tuple[str, ast.expr]]:
    for statement in body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    yield target.id, statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value and isinstance(statement.target, ast.Name):
            yield statement.target.id, statement.value


def _is_enum(node: ast.ClassDef) -> bool:
    return any(_last_name(base).endswith("Enum") for base in node.bases)


def _last_name(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _makes_a_typed_value(call: ast.Call) -> bool:
    return _last_name(call.func).lstrip("_")[:1].isupper()


def _japanese_texts(node: ast.AST | None, scope: _Scope, followed: tuple[ast.expr, ...] = ()) -> Iterator[str]:
    if node is None or isinstance(node, ast.Lambda):
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str) and _JAPANESE_LETTER.search(node.value):
            yield node.value
        return
    if isinstance(node, (ast.Name, ast.Attribute)):
        constant = scope.value_of(node)
        if constant is not None:
            if constant not in followed:
                yield from _japanese_texts(constant, scope, (*followed, constant))
            return
    if isinstance(node, ast.Call) and (_makes_a_typed_value(node) or _last_name(node.func) == "len"):
        return
    # 辞書の値は、種類ごとの表示の文であることが多く、その文で分けたことにならない
    parts = node.keys if isinstance(node, ast.Dict) else ast.iter_child_nodes(node)
    for part in parts:
        yield from _japanese_texts(part, scope, followed)


def _deciding_parts(node: ast.AST) -> list[ast.expr]:
    if isinstance(node, ast.Compare):
        return [node.left, *node.comparators]
    if isinstance(node, ast.MatchValue):
        return [node.value]
    if isinstance(node, ast.MatchMapping):
        return node.keys
    if isinstance(node, ast.Call):
        arguments = [*node.args, *(keyword.value for keyword in node.keywords)]
        if _last_name(node.func) in _TEXT_SEARCHES:
            return [node.func, *arguments]
        if _last_name(node.func) in _TEXT_CUTS:
            return arguments
    return []


def _branches_in(path: Path, root: Path) -> list[_Branch]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source, filename=str(path))
    relative = path.relative_to(root).as_posix()
    found = {
        _Branch(relative, part.lineno, text, lines[part.lineno - 1].strip())
        for node, scope in _nodes_with_scope(tree, _Scope.of_module(tree))
        for part in _deciding_parts(node)
        for text in _japanese_texts(part, scope)
    }
    return sorted(found, key=lambda branch: (branch.line, branch.text))


def _branches_under(root: Path) -> list[_Branch]:
    paths = sorted(root.rglob("*.py"))
    assert paths, f"no modules under {root}"
    return [branch for path in paths for branch in _branches_in(path, root)]


def _report(branches: list[_Branch]) -> str:
    return (
        "日本語の文字を見て分岐している。特定のシナリオの語が、決まりの条件に入っていないか確かめる:\n"
        + "\n".join(branch.explained() for branch in branches)
        + "\n直し方: 書かれた文字ではなく、宣言や状態から分かることで決める"
        " (例: 「棄権」と書かれたかではなく、その引数が省けるか)。"
        "どのシナリオにも同じに掛かる決まりなら、ユーザーの確認を得てから _ALLOWED に理由つきで足す。"
        "考え方は docs/scenario_free_rule_review.md"
    )


@cache
def _branches_in_watched_code() -> tuple[_Branch, ...]:
    return tuple(
        replace(branch, path=f"{package}/{branch.path}")
        for package in _WATCHED_PACKAGES
        for branch in _branches_under(_SOURCE_ROOT / package)
    )


def test_code_does_not_branch_on_japanese_text() -> None:
    """新しい世界の 3 つのパッケージのどのファイルにも、許可の一覧に無い、日本語の文字を見る分岐が無い。"""
    branches = [branch for branch in _branches_in_watched_code() if not any(entry.covers(branch) for entry in _ALLOWED)]

    assert branches == [], _report(branches)


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ('def f(given):\n    return given == "棄権"\n', "棄権"),
        ('def f(given):\n    return "棄権" != given\n', "棄権"),
        ('def f(given):\n    return "棄権" in given\n', "棄権"),
        ('def f(given):\n    return given not in ("none", "なし")\n', "なし"),
        ('def f(given):\n    return given in {"棄権": 1}\n', "棄権"),
        ('def f(given):\n    return given in frozenset({"棄権"})\n', "棄権"),
        ('def f(given, name):\n    return given == f"{name}の番"\n', "の番"),
        ('def f(given):\n    return given == normalize("NFKC", "キケン")\n', "キケン"),
        ('def f(given):\n    return "ｷｹﾝ" in given\n', "ｷｹﾝ"),
        ('def f(given):\n    match given:\n        case "棄権":\n            pass\n', "棄権"),
        ('def f(given):\n    match given:\n        case ["x", "a" | "棄権"]:\n            pass\n', "棄権"),
        ('def f(given):\n    match given:\n        case {"選び先": _}:\n            pass\n', "選び先"),
        ('def f(given):\n    return given.startswith(("no", "棄権"))\n', "棄権"),
        ('def f(given):\n    return given.find("棄権") >= 0\n', "棄権"),
        ('def f(given):\n    return "棄権・なし".find(given)\n', "棄権・なし"),
        ('import re\ndef f(given):\n    return re.search("棄権|なし", given)\n', "棄権|なし"),
        ('from re import fullmatch\ndef f(given):\n    return fullmatch("棄権", given)\n', "棄権"),
        ('import re\n_P = re.compile("棄権")\n', "棄権"),
        ('def f(given):\n    return given.partition("を選ぶ")\n', "を選ぶ"),
        ('_A = "棄権"\ndef f(given):\n    return _A in given\n', "棄権"),
        ('_A: str = "棄権"\ndef f(given):\n    return given.endswith(_A)\n', "棄権"),
        ('_A = "棄権"\n_ALL = (_A, "none")\ndef f(given):\n    return given in _ALL\n', "棄権"),
        ('_A = "棄権"\ndef f(given):\n    match given:\n        case K.x if given == _A:\n            pass\n', "棄権"),
        ('_A = ("none",)\n_A = (*_A, "棄権")\ndef f(given):\n    return given in _A\n', "棄権"),
        ('def f(given):\n    return any(word in given for word in ("棄権", "pass"))\n', "棄権"),
        ('_A = ("棄権", "pass")\ndef f(given):\n    return [word for word in _A if given.startswith(word)]\n', "棄権"),
        ('def f(given):\n    for word in ("棄権", "pass"):\n        if word in given:\n            return 1\n', "棄権"),
        (
            'class B:\n    _A = "棄権"\nclass C(B):\n    def f(self, given):\n        return given == self._A\n',
            "棄権",
        ),
        (
            'class B:\n    _A = "abstain"\nclass C:\n    _A = "棄権"\n'
            "    def f(self, given):\n        return given == self._A\n",
            "棄権",
        ),
        ('class C:\n    _A = "棄権"\n    def f(self, given):\n        return given == self._A\n', "棄権"),
        ('class C:\n    _A = "棄権"\ndef f(given):\n    return given == C._A\n', "棄権"),
        ('class C:\n    A = "棄権"\ndef f(given):\n    match given:\n        case C.A:\n            pass\n', "棄権"),
    ],
)
def test_branch_on_japanese_text_is_found(tmp_path: Path, source: str, text: str) -> None:
    """日本語の文字を、比較・match・文字列を探す呼び出しに使うと、直に書いても同じモジュールの定数に入れても見つかる。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")

    branches = _branches_under(tmp_path)

    assert [(branch.path, branch.text) for branch in branches] == [("module.py", text)]


@pytest.mark.parametrize(
    "source",
    [
        'def f(given):\n    return given == "abstain"\n',
        'def f(given):\n    return given.endswith("。") or "：" in given or given == "々"\n',
        'def f(given):\n    """棄権と書いたら ``given == "棄権"`` になる。"""\n    return given is None\n',
        'def f(ok):\n    return "棄権した。" if ok else "選んだ。"\n',
        '_A = "棄権"\ndef f(given):\n    return Reply(_A) if given else None\n',
        'def f(given):\n    raise ValueError("棄権できない")\n',
        'def f(given):\n    return given.replace("{名前}", "モリ")\n',
        '_NONE = "なし"\ndef f(given):\n    return (given or _NONE).split("\\n")\n',
        'class B:\n    _A = "棄権"\nclass C:\n    _A = "abstain"\n'
        "    def f(self, given):\n        return given == self._A\n",
        'def f(lines):\n    for word in ("見出し", "本文"):\n        lines.append(word)\n    return lines == []\n',
        '_NAMES = ("空腹", "満腹")\ndef f(level):\n    return level < len(_NAMES)\n',
        '_LABELS = {Kind.TODO: "やること"}\ndef f(kind):\n    return kind in _LABELS\n',
        'class K(Enum):\n    A = "棄権"\ndef f(kind):\n    return kind is K.A\n',
        '@dataclass\nclass C:\n    note: str = "なし"\n    def f(self):\n        return self.note == ""\n',
    ],
)
def test_japanese_text_outside_a_branch_is_not_found(tmp_path: Path, source: str) -> None:
    """英語や記号での分岐と、日本語の文を返す・置き換える・表の値に持つだけのコードは見つけない。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")

    assert _branches_under(tmp_path) == []


@pytest.mark.parametrize(
    "source",
    [
        "def f(given, wording):\n    return given == wording.abstain().text\n",
        '_A = DisplayName("棄権")\ndef f(given):\n    return given == _A\n',
        "from elsewhere import ABSTAIN\ndef f(given):\n    return given == ABSTAIN\n",
        'def f(given):\n    word = "棄権"\n    return given == word\n',
        'def f(given):\n    return {"棄権": 1}[given]\n',
        'def f(given):\n    return mentions(given, "棄権")\n',
        '_A = {"棄権"}\ndef f(given):\n    return _A & set(given)\n',
    ],
)
def test_shapes_the_check_gives_up_on(tmp_path: Path, source: str) -> None:
    """別の型を通る形、ほかのモジュールの定数、関数の中の変数、辞書を引く形、自作の関数、集合の演算は、分岐でも見つけない。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")

    assert _branches_under(tmp_path) == []


def test_every_allowed_branch_still_matches_the_code() -> None:
    """許可の一覧のどの項目も、いまのコードの分岐にちょうど 1 か所当たる。コードが消えたら一覧から外す。"""
    matches = {entry: sum(entry.covers(branch) for branch in _branches_in_watched_code()) for entry in _ALLOWED}

    assert matches == {entry: 1 for entry in _ALLOWED}


def test_allowed_branch_without_reason_is_rejected() -> None:
    """理由が空の項目は、許可の一覧に載せようとした時点で ValueError になる。"""
    with pytest.raises(ValueError):
        _AllowedBranch("game_world/module.py", 'if given == "棄権":', " ")


def test_allowed_branch_covers_only_the_written_code(tmp_path: Path) -> None:
    """許可の一覧が許すのは、ファイルとその行のコードが両方合う分岐だけで、同じファイルのほかの分岐は落ちる。"""
    (tmp_path / "module.py").write_text(
        'def f(given):\n    if given == "棄権":\n        return 1\n    if given == "棄権" or not given:\n        return 2\n',
        encoding="utf-8",
    )
    allowed = _AllowedBranch("module.py", 'if given == "棄権":', "例外の理由")

    left = [branch.line for branch in _branches_under(tmp_path) if not allowed.covers(branch)]

    elsewhere = _Branch("other.py", 2, "棄権", 'if given == "棄権":')

    assert left == [4]
    assert not allowed.covers(elsewhere)


def test_watching_an_empty_folder_fails(tmp_path: Path) -> None:
    """見張る先に Python のファイルが 1 つも無ければ、違反なしとせずに落ちる。"""
    with pytest.raises(AssertionError, match="no modules"):
        _branches_under(tmp_path)


def test_failure_message_names_the_place_and_how_to_fix(tmp_path: Path) -> None:
    """落ちたときの文面に、ファイルと行、見ている文字、代わりに何で決めるかが出る。"""
    (tmp_path / "module.py").write_text('_A = "棄権"\ndef f(given):\n    return _A in given\n', encoding="utf-8")

    message = _report(_branches_under(tmp_path))

    assert "module.py:3: '棄権' で分けている: return _A in given" in message
    assert "直し方" in message
    assert "docs/scenario_free_rule_review.md" in message
