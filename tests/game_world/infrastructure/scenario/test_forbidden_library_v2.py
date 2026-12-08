from __future__ import annotations

import re
from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario

_FORBIDDEN_LIBRARY = Path(__file__).parents[4] / "data" / "scenarios" / "forbidden_library_v2.yaml"


@pytest.fixture(scope="module")
def forbidden_library() -> LoadedScenario:
    return load_scenario(_FORBIDDEN_LIBRARY)


class TestForbiddenLibraryLoads:
    """禁書庫の新しい形式 (forbidden_library_v2.yaml) が、読み込みにそのまま通ることを保証する (#2468)。"""

    def test_loads_without_flaws_or_warnings(self, forbidden_library: LoadedScenario) -> None:
        """読み込むと、書き忘れた知覚の文を埋めた DesignWarning が 1 つも残らない (DesignFlaw があれば読み込み自体が落ちる)。"""
        assert forbidden_library.warnings == ()

    def test_kaito_starts_in_the_entrance_hall_and_rin_in_the_reading_room(
        self, forbidden_library: LoadedScenario
    ) -> None:
        """カイトは入口広間、リンは閲覧室から始まり、二人とも人柄と、入るときに渡す文を持つ。"""
        starts = {
            person.person: person.spawn_spot.spot_id for person in forbidden_library.design.initial_world().people
        }

        assert starts == {PersonId("kaito"): SpotId("entrance_hall"), PersonId("rin"): SpotId("reading_room")}
        assert set(forbidden_library.beings) == set(starts)
        assert set(forbidden_library.briefings) == set(starts)


class TestKnowledgeLivesInObjects:
    """二人の知識の違いは物 (手記・覚書) に置き、known_facts には自分が誰でなぜここにいるかだけを書くことを保証する。"""

    @pytest.mark.parametrize("clue", ["月", "水", "星", "ヴェル", "サイラム", "クライス", "断片語", "印"])
    def test_known_facts_hold_no_clue_of_the_lock(self, forbidden_library: LoadedScenario, clue: str) -> None:
        """二人の known_facts には、印の順 (月・水・星)、断片語、印の話が出てこない。"""
        facts = {person.value: briefing.known_facts.text for person, briefing in forbidden_library.briefings.items()}

        assert {person: text for person, text in facts.items() if clue in text} == {}


class TestOldToolNamesAreGone:
    """旧シナリオの文にあった古いツールの名前 (examine・talk・memo) が、エージェントに見える文に残っていないことを保証する。"""

    @pytest.mark.parametrize("tool", ["examine", "talk", "memo"])
    def test_scenario_text_does_not_name_old_tools(self, tool: str) -> None:
        """シナリオのファイルのどこにも、古いツールの名前が出てこない。英字と _ に挟まれた apprentice_memory のような鍵の一部は数えず、「examineして」のように和文に続くものは数える。"""
        assert re.findall(rf"(?<![A-Za-z_]){tool}(?![A-Za-z_])", _FORBIDDEN_LIBRARY.read_text(encoding="utf-8")) == []
