from __future__ import annotations

from ai_rpg_world.being.contract import EnvironmentEntry, Introduction
from ai_rpg_world.being.contract_json.entry_json import environment_entry_from_json, environment_entry_to_json


class TestEnvironmentEntryJson:
    """入るときの取り決めの JSON が、紹介された人と関係の文を落とさないことを保証する (#2346)。"""

    def test_entry_with_a_relation_note_survives_a_round_trip(self) -> None:
        """関係の文のある紹介と、関係の文の無い紹介を持つ取り決めを JSON にして読み戻すと、元と等しい。"""
        entry = EnvironmentEntry(
            environment_name="廃坑の山村",
            imposed_goal="金庫を開ける",
            introductions=(Introduction(name="サヨ", relation_note="あなたと同じ側"), Introduction(name="ゲン")),
            known_facts="坑道は暗い。",
        )

        assert environment_entry_from_json(environment_entry_to_json(entry)) == entry
