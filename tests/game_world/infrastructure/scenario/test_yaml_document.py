from __future__ import annotations

import subprocess
import sys

import pytest

from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document


class TestReadYamlDocument:
    """read_yaml_document が YAML を素の値に読み、書き方の誤りを場所つきの DesignFlaw にすることを保証する。"""

    def test_mapping_is_read_into_plain_values(self) -> None:
        """地図・列・文字・数・真偽は、dict・list・str・int・bool に読む。"""
        document = read_yaml_document(
            "spots:\n  mine:\n    name: 坑道\n    capacity: 3\n    outdoor: false\n    tags: [a, b]\n"
        )

        assert document.value == {
            "spots": {"mine": {"name": "坑道", "capacity": 3, "outdoor": False, "tags": ["a", "b"]}}
        }
        assert document.flaws == ()

    def test_duplicated_key_becomes_flaw_at_its_place(self) -> None:
        """同じ鍵を 2 回書くと、その鍵の場所を付けた DesignFlaw になる。"""
        document = read_yaml_document("spots:\n  mine:\n    name: 坑道\n    name: 縦穴\n")

        assert [flaw.location for flaw in document.flaws] == [DesignLocation("spot", "mine", "name")]

    def test_duplicated_declaration_name_becomes_flaw(self) -> None:
        """同じ名前の宣言を 2 回書くと、その宣言の場所を付けた DesignFlaw になる。"""
        document = read_yaml_document("spots:\n  mine: {name: a}\n  mine: {name: b}\n")

        assert [flaw.location for flaw in document.flaws] == [DesignLocation("spot", "mine", "")]

    def test_broken_yaml_becomes_flaw_on_the_world(self) -> None:
        """YAML として読めない文は、素の例外を出さず、世界の場所を付けた DesignFlaw 1 つになる。"""
        document = read_yaml_document("spots: [\n")

        assert len(document.flaws) == 1
        assert isinstance(document.flaws[0], DesignFlaw)
        assert document.flaws[0].location == DesignLocation("world", "world", "")

    @pytest.mark.parametrize(
        ("text", "place", "written"),
        [
            ("spots:\n  mine: name: 坑道\n", "line 2, column 13", "  mine: name: 坑道"),
            ("spots:\n  mine: *縦穴\n", "line 2, column 9", "  mine: *縦穴"),
            ("spots:\n  mine: {name: 坑道, tags: [a, b}\n", "line 2, column 31", "  mine: {name: 坑道, tags: [a, b}"),
        ],
    )
    def test_flaw_of_broken_yaml_shows_the_place_and_the_written_line(
        self, text: str, place: str, written: str
    ) -> None:
        """読めない文の DesignFlaw は、書き誤りの行と桁を示し、その行の文をそのまま抜き書きする。"""
        document = read_yaml_document(text)

        assert len(document.flaws) == 1
        assert place in document.flaws[0].reason
        assert written in document.flaws[0].reason

    @pytest.mark.parametrize(
        "text", ["spots:\n  mine:\t坑道\n", "spots:\n  mine: 坑道\t# 奥\n", "spots:\n\tmine: 坑道\n"]
    )
    def test_tab_outside_quotes_becomes_flaw(self, text: str) -> None:
        """字下げ、鍵の後ろ、値の後ろにタブを書いた文は、読まずに、そのタブの行を示す DesignFlaw 1 つになる。"""
        document = read_yaml_document(text)

        assert document.value is None
        assert len(document.flaws) == 1
        assert "line 2" in document.flaws[0].reason

    @pytest.mark.parametrize(
        ("text", "value"),
        [
            ("{ when:{ flag: lit } }", {"when": {"flag": "lit"}}),
            ("{ a:}", {"a": None}),
            ("{ when::{ flag: lit } }", {"when:": {"flag": "lit"}}),
        ],
    )
    def test_bracket_right_after_the_colon_inside_brackets_is_read(self, text: str, value: object) -> None:
        """括弧の中で「:」のすぐ後ろに空白を置かずに括弧を書いた文は、空白を置いた文と同じ値に読み、DesignFlaw を出さない。"""
        document = read_yaml_document(text)

        assert document.value == value
        assert document.flaws == ()


class TestLibyamlIsRequired:
    """libyaml の無い PyYAML では、別の決まりで読まずに、読み込みの段階で止まることを保証する。"""

    def test_importing_without_libyaml_stops_and_names_the_cause(self) -> None:
        """libyaml を読み込めない環境で yaml_document を import すると、libyaml が無いと述べる ImportError で止まる。"""
        without_libyaml = (
            "import sys; sys.modules['yaml._yaml'] = None; "
            "import ai_rpg_world.game_world.infrastructure.scenario.yaml_document"
        )

        finished = subprocess.run([sys.executable, "-c", without_libyaml], capture_output=True, text=True, check=False)

        assert finished.returncode != 0
        assert "ImportError: scenarios are read with libyaml" in finished.stderr
