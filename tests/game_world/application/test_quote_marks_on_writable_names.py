"""画面の "" が、そのまま引数に書ける名前にだけ付くことを、無人島以外のシナリオで保証する (#2742)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.application.action_tools import ActionTools
from ai_rpg_world.being.application.names_for_people import name_for
from ai_rpg_world.being.contract import OfferedBeingTools, TextWithPeople
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices, OfferActionChoicesCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_WORLD = WorldId("world")
_MINE_VILLAGE_PEOPLE = ("gen", "sayo")
_STATION_PEOPLE = ("mori", "sena", "kuze", "aoi", "hagi", "yura", "jin", "saki")


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_SCENARIOS / "mine_village_v2.yaml").design


@pytest.fixture(scope="module")
def station_drill() -> WorldDesign:
    return load_scenario(_SCENARIOS / "station_drill_v2.yaml").design


def _world_with(design: WorldDesign, everyone: tuple[str, ...], person: PersonId, spot: SpotId) -> CommandScope:
    store = SqliteWorldStore.create(
        ":memory:", world_id=_WORLD, scenario="s", scenario_hash="s", design=design, random=SeedableRandomSource(0)
    )
    OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
    scope = CommandScope(store, CommittedEventsDistributor())

    def put(session: WorldSession) -> None:
        for someone in everyone:
            session.people_register().name(PersonId(someone), DisplayName(someone))
        session.aggregates().whereabouts().teleport(PersonBody(person), design.nouns.spot_of(spot), WorldTick(0))

    scope.run(put)
    return scope


def _ways_out(design: WorldDesign, everyone: tuple[str, ...], person: PersonId, spot: SpotId) -> list[str]:
    here = DescribeScene(_world_with(design, everyone, person, spot), design)(DescribeSceneCommand(person)).here
    assert here is not None
    text = here.text.template if isinstance(here.text, TextWithPeople) else here.text
    return [line for line in text.splitlines() if " → " in line]


class TestWaysOut:
    """接続先の行で、引数に書けない道の名前には "" を付けず、travel_to に書ける行き先にだけ付けることを保証する。"""

    def test_mine_village_office_quotes_only_the_destinations(self, mine_village: WorldDesign) -> None:
        """廃坑の山村の事務所の接続先は「井戸と鉱山会社の事務所の道 → "井戸"」の形で、道の名前は "" の外に出る。"""
        lines = _ways_out(mine_village, _MINE_VILLAGE_PEOPLE, PersonId("gen"), SpotId("company_office"))

        assert lines[0] == '  - 井戸と鉱山会社の事務所の道 → "井戸"（通行可）'
        assert all(line.startswith("  - ") and '"' not in line.split(" → ")[0] for line in lines)

    def test_station_hall_quotes_only_the_destinations(self, station_drill: WorldDesign) -> None:
        """観測所の集会室の接続先も、「配膳用の裏口 → "物資庫"」のように、行き先にだけ "" が付く。"""
        lines = _ways_out(station_drill, _STATION_PEOPLE, PersonId("sena"), SpotId("hall"))

        assert '  - 配膳用の裏口 → "物資庫"（通行可） — ' in "\n".join(lines)
        assert all('"' not in line.split(" → ")[0] for line in lines)


class TestSectionRow:
    """区画の出入りの行で、引数に書けない区画の名前には "" を付けず、move に書く操作の名前にだけ付けることを保証する。"""

    def test_mine_village_cage_row_quotes_only_what_move_takes(self, mine_village: WorldDesign) -> None:
        """昇降機の乗り場のゲンの【選べる操作】は「昇降機の籠: "籠に乗り込む" (set_sub_location)」で、"" の中をそのまま move に書けば籠に乗り込む手になる。"""
        gen = PersonId("gen")
        scope = _world_with(mine_village, _MINE_VILLAGE_PEOPLE, gen, SpotId("lift_landing"))
        choices = OfferActionChoices(scope, mine_village)(OfferActionChoicesCommand(gen))
        tools = ActionTools(choices, OfferedBeingTools(), name_for, recall_limit=3)
        table = tools.candidate_table()
        assert table is not None

        assert '昇降機の籠: "籠に乗り込む" (set_sub_location)' in table.text.splitlines()
        move = tools.move_from(call_id="c", tool_name="set_sub_location", arguments={"move": "籠に乗り込む"})
        assert move is not None and dict(move.arguments) == {"move": "籠に乗り込む"}
