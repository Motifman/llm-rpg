"""DescribeScene が、ゲンと同じ場所にいる獣を、明るさに応じて呼び名・傷の具合・していることの行で場面に出すことを保証する。"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    MonsterId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_DUSKY_TUNNEL, _DARK_LANDING = SpotId("north_tunnel"), SpotId("lift_landing")

_BEASTS = """
monster_kinds:
  mine_beast:
    name: 坑道の獣
    description: 坑道の闇に棲みついた、熊ほどの大きさの獣。
    max_hp: 60
    attack: { damage: 15, every: 1 }
    senses: { sees_in_dark: true, hears_from: loud }
    temperament: hostile
    flees_below: never
    gives_up_after: 4
    wander_chance: 0
monster_spawns:
  tunnel_beasts: { kind: mine_beast, count: 2, home: north_tunnel, territory: [north_tunnel] }
  landing_beast: { kind: mine_beast, count: 1, home: lift_landing, territory: [lift_landing] }
"""


@pytest.fixture(scope="module")
def mine_with_beasts(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    root = tmp_path_factory.mktemp("scenarios")
    shutil.copytree(_SCENARIOS / "common", root / "common")
    scenario = root / "mine_with_beasts.yaml"
    scenario.write_text((_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8") + _BEASTS, encoding="utf-8")
    return load_scenario(scenario).design


def _scene_lines_of_gen_at(
    design: WorldDesign, spot: SpotId, prepare: Callable[[WorldSession], None] = lambda session: None
) -> list[str]:
    store = SqliteWorldStore.create(
        ":memory:",
        world_id=_WORLD,
        scenario="mine",
        scenario_hash="mine",
        design=design,
        random=SeedableRandomSource(0),
    )
    OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
    scope = CommandScope(store, CommittedEventsDistributor())

    def move_there(session: WorldSession) -> None:
        session.people_register().name(_GEN, DisplayName("ゲン"))
        session.aggregates().whereabouts().teleport(PersonBody(_GEN), design.nouns.spot_of(spot), WorldTick(0))

    scope.run(move_there)
    scope.run(prepare)
    scene = DescribeScene(scope, design)(DescribeSceneCommand(_GEN))
    assert scene.here is not None
    text = scene.here.text
    return (text.template if isinstance(text, TextWithPeople) else text).splitlines()


def _monster_lines(lines: list[str]) -> list[str]:
    start = lines.index("同じ場所にいる生き物:")
    end = next((i for i in range(start + 1, len(lines)) if not lines[i].startswith("  - ")), len(lines))
    return lines[start:end]


def _hurt(monster: str, amount: int) -> Callable[[WorldSession], None]:
    def hurt(session: WorldSession) -> None:
        session.aggregates().monster(MonsterId(monster)).take_damage(Damage(amount), _SAYO, WorldTick(0))

    return hurt


def test_two_resting_beasts_in_a_dusky_tunnel_are_listed_by_number(mine_with_beasts: WorldDesign) -> None:
    """薄暗い北の坑道に坑道の獣が 2 匹いれば、場面に「同じ場所にいる生き物:」の下に、番号つきの呼び名・健康・眠っているの行が 1 匹ずつ出る (同じ種類が世界に 3 匹いるため番号を付ける)。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL)

    assert _monster_lines(lines) == [
        "同じ場所にいる生き物:",
        '  - "坑道の獣 (1)" (健康、眠っている)',
        '  - "坑道の獣 (2)" (健康、眠っている)',
    ]


def test_beasts_keep_their_number_order_after_one_comes_back(mine_with_beasts: WorldDesign) -> None:
    """坑道の獣 (1) が事務所へ行って北の坑道へ戻り、居場所の並びで (2) より後になっても、場面には (1)・(2) の順で出る。"""

    def first_beast_leaves_and_returns(session: WorldSession) -> None:
        whereabouts = session.aggregates().whereabouts()
        first = MonsterBody(MonsterId("tunnel_beasts_1"))
        whereabouts.teleport(first, mine_with_beasts.nouns.spot_of(SpotId("company_office")), WorldTick(0))
        whereabouts.teleport(first, mine_with_beasts.nouns.spot_of(_DUSKY_TUNNEL), WorldTick(0))

    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL, first_beast_leaves_and_returns)

    assert [line for line in _monster_lines(lines) if "坑道の獣" in line] == [
        '  - "坑道の獣 (1)" (健康、眠っている)',
        '  - "坑道の獣 (2)" (健康、眠っている)',
    ]


def test_beast_hurt_below_seven_tenths_is_described_as_wounded(mine_with_beasts: WorldDesign) -> None:
    """HP 60 の獣が 20 の痛手で 40 (7 割未満) になると、その獣の行だけが「傷を負っている」に変わる。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL, _hurt("tunnel_beasts_1", 20))

    assert _monster_lines(lines)[1:] == [
        '  - "坑道の獣 (1)" (傷を負っている、眠っている)',
        '  - "坑道の獣 (2)" (健康、眠っている)',
    ]


def test_killed_beast_stays_in_the_scene_as_dead(mine_with_beasts: WorldDesign) -> None:
    """HP を 0 まで減らされた獣は場面から消えず、「(死んでいる)」の行で残る。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL, _hurt("tunnel_beasts_2", 60))

    assert _monster_lines(lines)[1:] == [
        '  - "坑道の獣 (1)" (健康、眠っている)',
        '  - "坑道の獣 (2)" (死んでいる)',
    ]


def test_beast_in_a_dark_landing_is_only_something_in_the_dark(mine_with_beasts: WorldDesign) -> None:
    """灯りの無いゲンには、暗い乗り場の獣は呼び名も傷の具合も分からず、「暗がりに何かがいる」とだけ出る。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DARK_LANDING)

    assert _monster_lines(lines) == ["同じ場所にいる生き物:", "  - 暗がりに何かがいる"]


def test_place_without_beasts_has_no_line_about_creatures(mine_with_beasts: WorldDesign) -> None:
    """獣のいない場所 (事務所) の場面には、生き物の見出しを出さない。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, SpotId("company_office"))

    assert "同じ場所にいる生き物:" not in lines
