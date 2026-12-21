"""DescribeScene が、ゲンと同じ場所にいる獣を、明るさに応じて呼び名・傷の具合・していることの行で場面に出すことを保証する。"""

from __future__ import annotations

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
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import mine_with_beasts as mine_with_beasts_design
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_DUSKY_TUNNEL, _DARK_LANDING = SpotId("north_tunnel"), SpotId("lift_landing")


@pytest.fixture(scope="module")
def mine_with_beasts(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    return mine_with_beasts_design(tmp_path_factory.mktemp("scenarios"))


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
        # 通路の向こうのサヨも場面に出るので、run と同じく名前を付けておく
        session.people_register().name(_GEN, DisplayName("ゲン"))
        session.people_register().name(_SAYO, DisplayName("サヨ"))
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
        session.aggregates().monster(MonsterId(monster)).take_damage(
            Damage(amount), _SAYO, WorldTick(0), happened=UNWATCHED
        )

    return hurt


def test_two_resting_beasts_in_a_dusky_tunnel_are_listed_by_number(mine_with_beasts: WorldDesign) -> None:
    """薄暗い北の坑道に坑道の獣が 2 匹いれば、場面に「同じ場所にいる生き物:」の下に、番号つきの呼び名・健康・眠っている・獣の種類の説明の行が 1 匹ずつ出る (同じ種類が世界に 3 匹いるため番号を付ける)。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL)

    assert _monster_lines(lines) == [
        "同じ場所にいる生き物:",
        '  - "坑道の獣 (1)" (健康、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
        '  - "坑道の獣 (2)" (健康、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
    ]


def test_beast_hurt_below_seven_tenths_is_described_as_wounded(mine_with_beasts: WorldDesign) -> None:
    """HP 60 の獣が 20 の痛手で 40 (7 割未満) になると、その獣の行だけが「傷を負っている」に変わり、打った人を追って「こちらを睨んでいる」になる。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL, _hurt("tunnel_beasts_1", 20))

    assert _monster_lines(lines)[1:] == [
        '  - "坑道の獣 (1)" (傷を負っている、こちらを睨んでいる) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
        '  - "坑道の獣 (2)" (健康、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
    ]


def test_killed_beast_stays_in_the_scene_as_dead(mine_with_beasts: WorldDesign) -> None:
    """HP を 0 まで減らされた獣は場面から消えず、「(死んでいる)」の行で残る。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DUSKY_TUNNEL, _hurt("tunnel_beasts_2", 60))

    assert _monster_lines(lines)[1:] == [
        '  - "坑道の獣 (1)" (健康、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
        '  - "坑道の獣 (2)" (死んでいる) — 坑道の闇に棲みついた、熊ほどの大きさの獣。',
    ]


def test_beast_in_a_dark_landing_is_only_something_in_the_dark(mine_with_beasts: WorldDesign) -> None:
    """灯りの無いゲンには、暗い乗り場の獣は呼び名も傷の具合も分からず、「暗がりに何かがいる」とだけ出る。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, _DARK_LANDING)

    assert _monster_lines(lines) == ["同じ場所にいる生き物:", "  - 暗がりに何かがいる"]


def test_place_without_beasts_has_no_line_about_creatures(mine_with_beasts: WorldDesign) -> None:
    """獣のいない場所 (事務所) の場面には、生き物の見出しを出さない。"""
    lines = _scene_lines_of_gen_at(mine_with_beasts, SpotId("company_office"))

    assert "同じ場所にいる生き物:" not in lines
