"""シナリオだけが持つ名前を、新しい世界のコードに書かないよう見張る (#2585、#2621)。

data/scenarios/*.yaml を読み込み、宣言の中の id (型の名前が Id・Name で終わる値) と、表示名・人物の名前を集める。
名前の一覧は手で持たない。シナリオや宣言の種類を足すと、ひとりでに対象になる。
どのシナリオも使う common/ の文にある語は、シナリオだけの名前ではないので外す。

見つけ方は、名前の形で分ける:

- 日本語の名前と、`power_out` のように語をつないだ id: コードの文字列のどこかにその名前があれば落とす。
  プロンプトの例文のような長い文の中も見る。名前の端と同じ種類の文字 (カタカナ・漢字・英数字) が続くときは、
  別の長い語の一部とみなして落とさない (「エンジン」の中の「ジン」、`power_outage` の中の `power_out`)
- 「北の坑道の水門」「南の坑道の水門」のように、1 つのシナリオが言い分けている物の呼び方 (「水門」):
  日本語の名前と同じに見る。ほかのシナリオか common/ の文にも出てくる呼び方は、ふつうの語なので外す
- `hall`・`flooded` のような 1 語の id や状態の名前: ふつうの語なので、その名前を入れる所に書いたときだけ落とす。
  同じ種類の型を作る呼び出し (`SpotId("hall")`、`PassageStateName("flooded")`) と、
  種類の合う `_id`・`_ids`・`.id` (後ろに `.value` が付いてもよい) との比較・match
- `item` のような 1 語の引数の名前と、「夜」のような 1 文字の表示名: ふつうの語で、入れる所からも見分けられないので落とさない

見ないもの (PR の欄とレビューで補う):

- 名前でない、仕掛けの中身 (毒のあるキノコの見分け方、番号で開く箱など)。名前を避けて書いた例文でも、
  そのシナリオを思わせることはある
- 別の長い語の一部とみなした名前 (「鉄金庫」と書いた中の「金庫」)
- docstring とコメント。エージェントには渡らない
- 名前を入れる所の外に書いた 1 語の id や状態の名前
  (`person.value == "mori"`、`state.value == "flooded"`、`str(spot_id) == "hall"`、定数に入れた `"hall"`)
- シナリオの文や前提 (名前でないもの)
"""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import Path

import pytest
import yaml

from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SOURCE_ROOT = _REPO_ROOT / "src/ai_rpg_world"
_WATCHED_PACKAGES = ("game_world", "being", "play_session", "experiment")
_SCENARIO_FOLDER = _REPO_ROOT / "data/scenarios"
_KINDS_OF_COMMON_WORDS = frozenset({"ArgumentName", "DisplayName"})
_SCENARIOS = tuple(sorted(_SCENARIO_FOLDER.glob("*.yaml")))
# 名前の端がひらがなのときは、続くひらがなが助詞か語の続きか分からないので、どちらでも名前とみなす
_LETTERS_THAT_CONTINUE_A_WORD = (r"[ァ-ヺー]", r"[一-龥々]", r"[A-Za-z0-9_]")


@dataclass(frozen=True)
class _ScenarioName:
    kind: str
    text: str
    scenario: str

    def is_of(self, kind: str) -> bool:
        # 変数の名前は型の名前を略したり足したりする (stage_id は WorldStageId、target_spot_id は SpotId)
        return kind == self.kind or (
            self.kind.endswith("Id") and kind.endswith("Id") and (self.kind.endswith(kind) or kind.endswith(self.kind))
        )

    def is_an_ordinary_word(self) -> bool:
        return len(self.text) == 1 or (self.text.isascii() and "_" not in self.text)

    def is_written_in(self, words: str) -> bool:
        if self.text not in words:
            return False
        before = "".join(f"(?<!{letter})" for letter in _letters_continuing(self.text[0]))
        after = "".join(f"(?!{letter})" for letter in _letters_continuing(self.text[-1]))
        return re.search(before + re.escape(self.text) + after, words) is not None


def _letters_continuing(edge: str) -> Iterator[str]:
    return (letter for letter in _LETTERS_THAT_CONTINUE_A_WORD if re.match(letter, edge))


@dataclass(frozen=True)
class _Mention:
    path: str
    line: int
    name: _ScenarioName
    source: str

    def explained(self) -> str:
        return (
            f"{self.path}:{self.line}: {self.name.text!r} は"
            f" {self.name.scenario} が宣言した名前 ({self.name.kind}): {self.source}"
        )


def _parts_of(value: object) -> Iterator[object]:
    if isinstance(value, Mapping):
        yield from value.keys()
        yield from value.values()
    elif isinstance(value, (tuple, list, set, frozenset)):
        yield from value
    elif type(value).__module__.startswith("ai_rpg_world."):
        yield from getattr(value, "__dict__", {}).values()


def _named_values_in(design: object) -> Iterator[tuple[str, str]]:
    seen: set[int] = set()
    waiting = [design]
    while waiting:
        value = waiting.pop()
        if isinstance(value, (str, Enum)) or id(value) in seen:
            continue
        seen.add(id(value))
        kind = type(value).__name__
        parts = list(_parts_of(value))
        if kind.endswith(("Id", "Name")):
            yield from ((kind, part) for part in parts if isinstance(part, str))
        waiting.extend(parts)


def _names_declared_by(scenario: Path, loaded: LoadedScenario) -> Iterator[_ScenarioName]:
    for kind, text in _named_values_in(loaded.design):
        yield _ScenarioName(kind, text, scenario.name)
    for being in loaded.beings.values():
        yield _ScenarioName("being.name", str(being["name"]), scenario.name)


def _nouns_told_apart(names: Iterable[_ScenarioName], texts: Mapping[str, str]) -> Iterator[_ScenarioName]:
    names_ending_with: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    for name in names:
        _, joined, noun = name.text.rpartition("の")
        if joined and noun:
            names_ending_with[name.scenario, noun].add(name.text)
    for (scenario, noun), told_apart in names_ending_with.items():
        elsewhere = (text for written_in, text in texts.items() if written_in != scenario)
        if len(told_apart) > 1 and not any(noun in text for text in elsewhere):
            yield _ScenarioName("noun", noun, scenario)


def _texts_written_in(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    for part in _parts_of(node):
        yield from _texts_written_in(part)


@cache
def _declared_names() -> tuple[_ScenarioName, ...]:
    assert _SCENARIOS, f"no scenarios under {_SCENARIO_FOLDER}"
    texts = {
        path.name: path.read_text(encoding="utf-8")
        for path in (*_SCENARIOS, *(_SCENARIO_FOLDER / "common").glob("*.yaml"))
    }
    shared = {
        text
        for common in (_SCENARIO_FOLDER / "common").glob("*.yaml")
        for text in _texts_written_in(yaml.load(texts[common.name], Loader=yaml.CSafeLoader))
    }
    names = {
        name
        for scenario in _SCENARIOS
        for name in _names_declared_by(scenario, load_scenario(scenario))
        if name.text not in shared
    }
    return tuple(names | set(_nouns_told_apart(names, texts)))


def _last_name(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _strings_in(nodes: Iterable[ast.AST]) -> Iterator[ast.Constant]:
    for node in nodes:
        for part in ast.walk(node):
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                yield part


def _docstrings_in(tree: ast.Module) -> set[ast.Constant]:
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }


def _kind_of_id_held_by(node: ast.expr) -> str | None:
    holder = node.value if isinstance(node, ast.Attribute) and node.attr == "value" else node
    kind = "".join(word.capitalize() for word in _last_name(holder).removesuffix("s").split("_"))
    return kind if kind.endswith("Id") else None


def _strings_compared(node: ast.expr) -> Iterator[ast.Constant]:
    # 添字や引数の中の文字列は、保存の欄の名前など、比べている相手とは別のもの
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for element in node.elts:
            yield from _strings_compared(element)
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node


def _strings_put_as(tree: ast.Module) -> Iterator[tuple[str, ast.Constant]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            written = [*node.args, *(keyword.value for keyword in node.keywords)]
            yield from ((_last_name(node.func), string) for string in _strings_in(written))
        elif isinstance(node, ast.Compare):
            compared = [node.left, *node.comparators]
            for kind in filter(None, map(_kind_of_id_held_by, compared)):
                yield from ((kind, string) for part in compared for string in _strings_compared(part))
        elif isinstance(node, ast.Match):
            kind_matched = _kind_of_id_held_by(node.subject)
            if kind_matched is not None:
                yield from ((kind_matched, string) for string in _strings_in(case.pattern for case in node.cases))


def _mentions_in(path: Path, root: Path, names: tuple[_ScenarioName, ...]) -> list[_Mention]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source, filename=str(path))
    telling = {name.text: name for name in names if not name.is_an_ordinary_word()}.values()
    ordinary = [name for name in names if name.is_an_ordinary_word() and name.kind not in _KINDS_OF_COMMON_WORDS]
    docstrings = _docstrings_in(tree)
    found = {
        (string.lineno, name)
        for string in _strings_in([tree])
        if string not in docstrings
        for name in telling
        if name.is_written_in(string.value)
    }
    found |= {
        (string.lineno, name)
        for kind, string in _strings_put_as(tree)
        for name in ordinary
        if string.value == name.text and name.is_of(kind)
    }
    relative = path.relative_to(root).as_posix()
    return [
        _Mention(relative, line, name, lines[line - 1].strip())
        for line, name in sorted(found, key=lambda place: (place[0], place[1].text))
    ]


def _mentions_under(root: Path, names: tuple[_ScenarioName, ...]) -> list[_Mention]:
    paths = sorted(root.rglob("*.py"))
    assert paths, f"no modules under {root}"
    return [mention for path in paths for mention in _mentions_in(path, root, names)]


def _report(mentions: list[_Mention]) -> str:
    return (
        "シナリオだけが持つ名前がコードに書かれている。ほかのシナリオでは成り立たない決まりになる:\n"
        + "\n".join(mention.explained() for mention in mentions)
        + "\n直し方: その名前だから起きることは、シナリオの宣言 (条件・効果・文) に書く。"
        "コードでは、宣言の種類や状態から分かることで決める。"
        "例文なら、世界の事実に読めない形 (何を書く欄かを言う) に替えるか、例を無くす。"
        "シナリオと関係なく語が重なっただけなら、コードかシナリオのどちらかを、何の名前か分かる別の語にする。"
        "考え方は docs/scenario_free_rule_review.md"
    )


@pytest.mark.parametrize("package", _WATCHED_PACKAGES)
def test_code_does_not_mention_scenario_names(package: str) -> None:
    """新しい世界の 4 つのパッケージのどの文字列にも、YAML のシナリオだけが持つ id と表示名が、文の一部としても書かれていない。"""
    mentions = _mentions_under(_SOURCE_ROOT / package, _declared_names())

    assert mentions == [], _report(mentions)


def test_shared_texts_do_not_mention_scenario_names() -> None:
    """どのシナリオにも渡る common/ の文にも、1 つのシナリオだけが持つ名前が混ざっていない。"""
    telling = [name for name in _declared_names() if not name.is_an_ordinary_word()]
    texts = {
        text
        for common in (_SCENARIO_FOLDER / "common").glob("*.yaml")
        for text in _texts_written_in(yaml.load(common.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader))
    }

    assert [(name, text) for text in texts for name in telling if name.is_written_in(text)] == []


_SECTIONS_WITHOUT_IDS = frozenset(
    {
        "includes",
        "introduction",
        "rules",
        "refusal_texts",
        "time",
        "initial_stage",
        "ending",
        "monster_doing",
        "monster_perceptions",
    }
)


@pytest.mark.parametrize("scenario", _SCENARIOS, ids=lambda path: path.stem)
def test_every_id_written_in_the_scenario_is_collected(scenario: Path) -> None:
    """設定だけの節を除くと、シナリオの YAML のどの節の鍵も id で、1 つ残らず集まる。節の種類が増えても落ちて気づける。"""
    written = yaml.load(scenario.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)
    ids = {declared_id for section in written.keys() - _SECTIONS_WITHOUT_IDS for declared_id in written[section]}

    collected = {name.text for name in _declared_names() if name.scenario == scenario.name}

    assert len(ids) > 10
    assert ids - collected == set()


@pytest.mark.parametrize(
    ("kind", "text", "scenario"),
    [
        ("ObjectId", "main_distribution_panel", "station_drill_v2.yaml"),
        ("InteractionId", "cut_power", "station_drill_v2.yaml"),
        ("StateKeyId", "steps_done", "station_drill_v2.yaml"),
        ("GroupId", "keeper", "station_drill_v2.yaml"),
        ("SpotSectionId", "cage", "mine_village_v2.yaml"),
        ("DiscoverableId", "lift_cable", "mine_village_v2.yaml"),
        ("ArgumentName", "first_word", "forbidden_library_v2.yaml"),
        ("DisplayName", "追放の投票", "station_drill_v2.yaml"),
        ("DisplayName", "人を襲う", "station_drill_v2.yaml"),
        ("being.name", "モリ", "station_drill_v2.yaml"),
    ],
)
def test_nested_ids_and_display_names_are_collected(kind: str, text: str, scenario: str) -> None:
    """節の中に入れ子で書かれた id と、表示名・人物の名前も、種類とシナリオの名前つきで集まる。"""
    assert _ScenarioName(kind, text, scenario) in _declared_names()


@pytest.mark.parametrize("text", ["少し空腹", "やや感じる"])
def test_words_every_scenario_shares_are_not_collected(text: str) -> None:
    """common/ の文にある語は、宣言から集まっても、シナリオだけの名前に数えない。"""
    assert text not in {name.text for name in _declared_names()}


def test_noun_told_apart_by_one_scenario_is_collected() -> None:
    """廃坑の山村が北と南で言い分けている「水門」は、それだけでもシナリオの名前として集まる。"""
    assert _ScenarioName("noun", "水門", "mine_village_v2.yaml") in _declared_names()


def test_noun_other_texts_also_use_is_not_collected() -> None:
    """言い分けている呼び方でも、ほかのシナリオか common の文に出てくる語と、1 つの名前にしか無い語は集めない。"""
    names = [
        _ScenarioName("DisplayName", text, "station.yaml")
        for text in ("北の水門", "南の水門", "東の通路", "西の通路", "奥の品物", "棚の品物", "壁の写真")
    ]
    texts = {"station.yaml": "水門 通路 品物 写真", "village.yaml": "細い通路", "ja_default.yaml": "品物を渡す"}

    assert [noun.text for noun in _nouns_told_apart(names, texts)] == ["水門"]


_NAMES = (
    _ScenarioName("FlagId", "power_out", "station.yaml"),
    _ScenarioName("SpotId", "hall", "station.yaml"),
    _ScenarioName("OutcomeId", "ejected", "station.yaml"),
    _ScenarioName("WorldStageId", "meeting", "station.yaml"),
    _ScenarioName("DisplayName", "追放の投票", "station.yaml"),
    _ScenarioName("DisplayName", "夜", "station.yaml"),
    _ScenarioName("DisplayName", "金庫", "station.yaml"),
    _ScenarioName("DisplayName", "人を襲う", "station.yaml"),
    _ScenarioName("being.name", "ジン", "station.yaml"),
    _ScenarioName("ArgumentName", "item", "station.yaml"),
    _ScenarioName("PassageStateName", "flooded", "station.yaml"),
)


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ('def f(flags):\n    return flags.is_raised("power_out")\n', "power_out"),
        ('_BLACKOUT = "power_out"\n', "power_out"),
        ('def f(decision):\n    return decision.name.text == "追放の投票"\n', "追放の投票"),
        ('def f(table):\n    return table["追放の投票"]\n', "追放の投票"),
        ('_PROMPT = "「金庫や鍵の話が出たとき」のように場面で書く"\n', "金庫"),
        ('_PROMPT = "例: ジンは来ると言った"\n', "ジン"),
        ('_PROMPT = "エンジンとジンは別"\n', "ジン"),
        ('_PROMPT = "ここで人を襲うと分かる"\n', "人を襲う"),
        ('def f(n):\n    return f"{n} 件。「追放の投票」のような決めごと"\n', "追放の投票"),
        ('_EXAMPLE = "power_out が立つと暗くなる"\n', "power_out"),
        ('def f():\n    return SpotId("hall")\n', "hall"),
        ('def f():\n    return value_object.SpotId(value="hall")\n', "hall"),
        ('def f():\n    return PassageStateName("flooded")\n', "flooded"),
        ('def f(person):\n    return person.spot_id.value == "hall"\n', "hall"),
        ('def f(spot):\n    return spot.id.value == "hall"\n', "hall"),
        ('def f(target_spot_id):\n    return target_spot_id == "hall"\n', "hall"),
        ('def f(stage_id):\n    return stage_id.value == "meeting"\n', "meeting"),
        ('def f(spot_ids):\n    return "hall" in spot_ids\n', "hall"),
        ('def f(outcome_id):\n    return outcome_id in ("ejected", "won")\n', "ejected"),
        ('def f(o):\n    match o.outcome_id.value:\n        case "won" | "ejected":\n            pass\n', "ejected"),
    ],
)
def test_scenario_name_in_code_is_found(tmp_path: Path, source: str, text: str) -> None:
    """語をつないだ id と日本語の名前はどこに書いても、1 語の id や状態の名前は、それを入れる所に書くと見つかる。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")

    mentions = _mentions_under(tmp_path, _NAMES)

    assert [(mention.path, mention.name.text) for mention in mentions] == [("module.py", text)]


@pytest.mark.parametrize(
    "source",
    [
        'def f(request):\n    return request.get("hall")\n',
        'def f(kind):\n    return kind.value == "hall"\n',
        'def f(person):\n    return person.spot_id.value == "ejected_by_wind"\n',
        'def f():\n    return ItemSpecId("hall")\n',
        'def f(tool_call_id):\n    return tool_call_id == "hall"\n',
        'def f(saved, spot_id):\n    return spot_id.value in saved["hall"]\n',
        'def f(saved, spot_id):\n    return saved.get("hall") == spot_id.value\n',
        'def f():\n    """power_out が立つと暗くなる。"""\n',
        'def f():\n    return ArgumentName("item")\n',
        'def f():\n    return DisplayName("夜")\n',
        'def f(person):\n    return person.spot_id.value == "item"\n',
        "power_out = 1\n",
        '_PROMPT = "エンジンが組み立てた文"\n',
        '_PROMPT = "ジンジャーを飲む"\n',
        '_PROMPT = "大金庫と金庫室"\n',
        'def f():\n    return "power_outage"\n',
    ],
)
def test_unrelated_code_is_not_found(tmp_path: Path, source: str) -> None:
    """id を入れる所の外の 1 語、別の種類の id、1 語の引数の名前、1 文字の表示名、docstring、別の長い語の一部、変数の名前は見つけない。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")

    assert _mentions_under(tmp_path, _NAMES) == []


def test_watching_an_empty_folder_fails(tmp_path: Path) -> None:
    """見張る先に Python のファイルが 1 つも無ければ、違反なしとせずに落ちる。"""
    with pytest.raises(AssertionError, match="no modules"):
        _mentions_under(tmp_path, _NAMES)


def test_failure_message_names_the_scenario_and_how_to_fix(tmp_path: Path) -> None:
    """落ちたときの文面に、ファイルと行、どのシナリオの何の名前か、代わりにどうするかが出る。"""
    (tmp_path / "module.py").write_text('def f(flags):\n    return flags.is_raised("power_out")\n', encoding="utf-8")

    message = _report(_mentions_under(tmp_path, _NAMES))

    assert "module.py:2: 'power_out' は station.yaml が宣言した名前 (FlagId)" in message
    assert "直し方" in message
    assert "docs/scenario_free_rule_review.md" in message
