"""persistence.md の「記憶の読み方」の SQL が、スタブの run の OUT に流して読めることを見張る (#2346)。

分析は sqlite3 で 2 つのファイルを読む。文書の SQL が古くなると、読み方を教える文書が嘘になるので、テストは文書から SQL を読み出して流す。
"""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from scripts.run_scenario_experiment import main  # noqa: E402

_DOC = _REPO_ROOT / "docs" / "environment_model" / "design" / "persistence.md"
_MAY_BE_EMPTY = "-- 空のこともある"


def _queries_in_the_reading_section() -> list[tuple[str, str]]:
    text = _DOC.read_text(encoding="utf-8")
    section = text.split("### 記憶の読み方", 1)[1].split("\n### ", 1)[0]
    queries = []
    for block in re.findall(r"```sql\n(.*?)```", section, re.S):
        file_line, _, rest = block.partition("\n")
        queries.append((file_line.removeprefix("-- ").strip(), block))
    return queries


@pytest.fixture(scope="module")
def stub_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("reading") / "run"
    main(["--profile", "smoke_stub_game_world", "--out", str(out)])
    return out


def _rows(out: Path, file: str, query: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(out / file) as connection:
        return connection.execute(query).fetchall()


class TestReadingMemoryInPersistenceDoc:
    """persistence.md の「記憶の読み方」に載せた SQL を、スタブの run の world.sqlite と beings.sqlite に流して読めることを保証する。"""

    def test_section_lists_queries_for_both_files(self) -> None:
        """記憶の読み方の節には、world.sqlite を読む SQL と beings.sqlite を読む SQL が両方あり、読むファイルはその 2 つだけ (読み出し方が壊れて空振りしないため)。"""
        files = [file for file, _ in _queries_in_the_reading_section()]

        assert set(files) == {"world.sqlite", "beings.sqlite"}
        assert len(files) >= 8

    def test_every_query_reads_rows_from_the_stub_run(self, stub_run: Path) -> None:
        """節のどの SQL も、スタブで 3 tick 回した OUT に流すと誤り無く読め、空のこともあると書いたもの以外は 1 行以上を返す。"""
        empty = [
            query
            for file, query in _queries_in_the_reading_section()
            if not _rows(stub_run, file, query) and _MAY_BE_EMPTY not in query
        ]

        assert empty == []

    def test_no_column_comes_back_entirely_null(self, stub_run: Path) -> None:
        """節の SQL が返す列に、すべての行で null の列は無い。json_extract はキーを間違えても null を返すので、名前の間違いをここで見つける。"""
        all_null = [
            (query, column)
            for file, query in _queries_in_the_reading_section()
            if (rows := _rows(stub_run, file, query))
            for column in range(len(rows[0]))
            if all(row[column] is None for row in rows)
        ]

        assert all_null == []

    def test_every_column_is_named(self, stub_run: Path) -> None:
        """節の SQL が返すどの列にも、as で名前が付いている。名前が無いと、列の数字が何を指すかが読み手の暗黙の了解になるため。"""
        unnamed = []
        for file, query in _queries_in_the_reading_section():
            with sqlite3.connect(stub_run / file) as connection:
                names = [column[0] for column in connection.execute(query).description]
            unnamed += [(query, name) for name in names if "(" in name or name == "*"]

        assert unnamed == []

    def test_cast_query_maps_each_person_to_a_being(self, stub_run: Path) -> None:
        """節の最初の SQL (配役) は、4 人の人と Being の ID と名前の対応を返す。"""
        file, query = _queries_in_the_reading_section()[0]

        rows = _rows(stub_run, file, query)

        assert sorted(rows) == [
            ("gen", "gen", "ゲン"),
            ("haru", "haru", "ハル"),
            ("mio", "mio", "ミオ"),
            ("sayo", "sayo", "サヨ"),
        ]
