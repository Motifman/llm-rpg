"""操作の成功の文に差し込んだ世界の値が、効果を当てた後の世界から読まれることを、小さな観測所のシナリオで保証する (#2485)。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue
from ai_rpg_world.game_world.application.action.action_reply import ActionDone
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.look_around import LookAround, LookAroundCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.domain.declaration.verb.object_looks_declaration import NoLook
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.perception.surroundings import VisibleSurroundings
from ai_rpg_world.game_world.domain.value_object import DescriptionText, ObjectId, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.observatory_scenario import load_observatory

_WORLD = WorldId("world")
_HARU, _MIO = PersonId("haru"), PersonId("mio")


class _Observatory:
    def __init__(self, design: WorldDesign) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="observatory",
            scenario_hash="observatory",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.scope = CommandScope(store, CommittedEventsDistributor())
        self.design = design
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def put(self, person: PersonId, spot: str) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .whereabouts()
                .teleport(PersonBody(person), self.design.nouns.spot_of(SpotId(spot)), session.clock().now())
            )
        )

    def noticed(self, person: PersonId, target: str, how: str, **arguments: JsonValue) -> str:
        reply = self._take(
            TakeChosenActionCommand(
                person,
                AgentMove(call_id="call", tool_name="interact", arguments={"target": target, "how": how, **arguments}),
            )
        )
        self.scope.run(lambda session: session.aggregates().vitals(person).start_action(busy_until(WorldTick(0))))
        assert isinstance(reply, ActionDone), reply
        return str(reply.outcome.noticed.template.template)


@pytest.fixture
def observatory(tmp_path: Path) -> _Observatory:
    return _Observatory(load_observatory(tmp_path))


class TestPositionBoard:
    """位置表示盤を見る操作の成功の文に、見た時点の各場所の人数が入ることを保証する。"""

    def test_board_shows_how_many_are_in_each_place(self, observatory: _Observatory) -> None:
        """ハルとミオが食堂にいるとき、表示を見たハルの成功の文には、食堂に 2 人、機関室に 0 人と出る。"""
        assert observatory.noticed(_HARU, "位置表示盤", "表示を見る") == (
            "位置表示盤には、食堂に 2 人、機関室に 0 人と出ている。"
        )

    def test_board_shows_new_counts_after_someone_moves(self, observatory: _Observatory) -> None:
        """一度見たあとミオが機関室へ移ってから見直すと、食堂に 1 人、機関室に 1 人に変わる。"""
        observatory.noticed(_HARU, "位置表示盤", "表示を見る")
        observatory.put(_MIO, "machine_room")

        assert observatory.noticed(_HARU, "位置表示盤", "表示を見る") == (
            "位置表示盤には、食堂に 1 人、機関室に 1 人と出ている。"
        )


class TestDutyRoster:
    """当番表に書いた文が、書く操作と読む操作の成功の文に、効果を当てた後の値で入ることを保証する。"""

    def test_reading_before_anything_is_written_shows_the_words_for_empty(self, observatory: _Observatory) -> None:
        """まだ何も書かれていない当番表を読むと、when_empty の「まだ何も書かれていない」が入る。"""
        assert observatory.noticed(_HARU, "当番表", "当番表を読む") == "当番表には「まだ何も書かれていない」とある。"

    def test_writing_shows_the_text_just_written(self, observatory: _Observatory) -> None:
        """「機関室は異常なし」と書く操作の成功の文には、書く前の空ではなく、今書いた文が入る。"""
        noticed = observatory.noticed(_HARU, "当番表", "当番表に書く", body="機関室は異常なし")

        assert noticed == "当番表に「機関室は異常なし」と書いた。"

    def test_someone_else_reads_what_was_written(self, observatory: _Observatory) -> None:
        """ハルが書いたあとにミオが読むと、ミオの成功の文にハルの書いた文が入る。"""
        observatory.noticed(_HARU, "当番表", "当番表に書く", body="機関室は異常なし")

        assert observatory.noticed(_MIO, "当番表", "当番表を読む") == "当番表には「機関室は異常なし」とある。"


class TestDutyRosterLooks:
    """当番表の見え方に、場面を組む時点で書かれている文が入ることを、見渡す処理 (LookAround) を通して保証する。"""

    def _look(self, observatory: _Observatory) -> NoLook | DescriptionText:
        surroundings = LookAround(observatory.scope, observatory.design)(LookAroundCommand(_MIO))
        assert isinstance(surroundings, VisibleSurroundings)
        return next(seen.look for seen in surroundings.objects if seen.declaration.object_id == ObjectId("duty_roster"))

    def test_look_shows_the_words_for_empty_while_nothing_is_written(self, observatory: _Observatory) -> None:
        """まだ何も書かれていない当番表を見渡すと、when_empty の文で「「何も書かれていない」と書いてある」に見える。"""
        assert self._look(observatory) == DescriptionText("「何も書かれていない」と書いてある")

    def test_look_shows_what_was_written_since(self, observatory: _Observatory) -> None:
        """ハルが「機関室は異常なし」と書いたあとに見渡すと、当番表はその文が書いてあるように見える。"""
        observatory.noticed(_HARU, "当番表", "当番表に書く", body="機関室は異常なし")

        assert self._look(observatory) == DescriptionText("「機関室は異常なし」と書いてある")

    def test_braces_written_by_someone_show_as_letters(self, observatory: _Observatory) -> None:
        """当番表に「{target}」と書かれていても、見え方には人を指さず、そのままの文字で「「{target}」と書いてある」と出る。"""
        observatory.noticed(_HARU, "当番表", "当番表に書く", body="{target}")

        assert self._look(observatory) == DescriptionText("「{target}」と書いてある")
