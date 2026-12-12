"""廃坑の山村 v2 で、灯りの残りが持ち物の行に段の言葉で出て、灯が残るうちは油を足せないことを保証する (#2457)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue, TextWithPeople
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    DisplayName,
    ItemSpecId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_GEN = PersonId("gen")
_NAMES = {PersonId("haru"): "ハル", PersonId("mio"): "ミオ", _GEN: "ゲン", PersonId("sayo"): "サヨ"}
_LIGHT_LAMP = {"target": "カンテラ", "how": "油を足して灯す"}
_MAKE_TORCH = {"target": "隅の布切れと油の瓶", "how": "布切れと油の瓶を使う"}
_FLAME = 'カンテラの灯" — カンテラに灯した火。手に持っているあいだ辺りを照らす。油が尽きれば消える。'
_TORCH = 'たいまつ" — 布を巻いて油を染ませた棒。手に持って燃えているあいだは辺りが見える。'


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _Gen:
    """廃坑の山村 v2 を開き、ゲンを決めた場所に置いて、行動を選ばせ、時間を進め、場面を見せる。"""

    def __init__(self, design: WorldDesign, spot: str) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=WorldId("world"),
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=WorldId("world"), design=design))
        self.events: list[DomainEvent] = []
        distributor = CommittedEventsDistributor()
        distributor.register_receiver(self)
        self.scope = CommandScope(store, distributor)
        self.design = design

        def place(session: WorldSession) -> None:
            # 戸口の向こうのサヨも場面に出るので、run と同じく全員に名前を付けておく
            for person, name in _NAMES.items():
                session.people_register().name(person, DisplayName(name))
            session.aggregates().whereabouts().teleport(
                PersonBody(_GEN), design.nouns.spot_of(SpotId(spot)), WorldTick(0)
            )

        self.scope.run(place)
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.events.extend(events)

    def chooses(self, tool_name: str, **arguments: JsonValue) -> ActionDone | ActionRefused | TurnGuidance:
        reply = self._take(
            TakeChosenActionCommand(_GEN, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments))
        )
        self.scope.run(lambda session: session.aggregates().vitals(_GEN).start_action(busy_until(WorldTick(0))))
        return reply

    def let_time_pass(self, ticks: int) -> None:
        for _ in range(ticks):
            self.scope.run(lambda session: session.clock().advance(self.design.day_night))

    def count_of(self, spec: str) -> Count:
        return self.scope.run(lambda session: session.facts().inventory(_GEN).count_of(ItemSpecId(spec)))

    def belonging_line_of(self, name: str) -> str:
        [line] = self.belonging_lines_of(name)
        return line

    def belonging_lines_of(self, name: str) -> list[str]:
        scene = DescribeScene(self.scope, self.design)(DescribeSceneCommand(_GEN))
        assert scene.here is not None
        text = scene.here.text
        lines = (text.template if isinstance(text, TextWithPeople) else text).splitlines()
        return [line for line in lines if line.startswith(f'  - "{name}"')]


class TestLampFlameShowsWhatIsLeft:
    """カンテラの灯 (16 tick で尽きる) の持ち物の行が、灯した後の時間に応じて残りの段の言葉を添えることを保証する。"""

    @pytest.mark.parametrize(
        ("ticks_after_lighting", "left"),
        [(0, "まだ十分に燃えている"), (8, "半分ほど"), (15, "残りわずか")],
    )
    def test_flame_in_the_pack_says_how_much_is_left(
        self, mine_village: WorldDesign, ticks_after_lighting: int, left: str
    ) -> None:
        """灯した直後は「まだ十分に燃えている」、8 tick 後は「半分ほど」、尽きる 1 tick 前は「残りわずか」と、荷の中の灯の行に括弧で添える。"""
        gen = _Gen(mine_village, "company_office")
        gen.chooses("interact", **_LIGHT_LAMP)
        gen.let_time_pass(ticks_after_lighting)

        assert gen.belonging_line_of("カンテラの灯") == f'  - "{_FLAME} ({left})'

    def test_held_flame_says_it_is_held_and_how_much_is_left(self, mine_village: WorldDesign) -> None:
        """手に持った灯の行は「(手に持っている、半分ほど)」と、手に持っていることと残りを 1 つの括弧に並べる。"""
        gen = _Gen(mine_village, "company_office")
        gen.chooses("interact", **_LIGHT_LAMP)
        gen.chooses("hold_item", item="カンテラの灯")
        gen.let_time_pass(8)

        assert gen.belonging_line_of("カンテラの灯") == f'  - "{_FLAME} (手に持っている、半分ほど)'

    def test_item_that_does_not_burn_out_has_nothing_added(self, mine_village: WorldDesign) -> None:
        """燃え尽きる時間を持たないカンテラの油の行には、時間がたっても残りの言葉が添わない。"""
        gen = _Gen(mine_village, "company_office")
        gen.let_time_pass(8)

        assert gen.belonging_line_of("カンテラの油") == '  - "カンテラの油" x3 — カンテラに足す油の小瓶。'


class TestTorchShowsWhatIsLeft:
    """たいまつ (24 tick で尽きる) も、カンテラの灯と同じ段の言葉で残りを添えることを保証する。"""

    @pytest.mark.parametrize(
        ("ticks_after_making", "left"),
        [(0, "まだ十分に燃えている"), (12, "半分ほど"), (23, "残りわずか")],
    )
    def test_torch_says_how_much_is_left(self, mine_village: WorldDesign, ticks_after_making: int, left: str) -> None:
        """鍛冶場でたいまつを作った直後・12 tick 後・尽きる 1 tick 前に、行の残りの言葉が変わる。"""
        gen = _Gen(mine_village, "smithy")
        gen.chooses("interact", **_MAKE_TORCH)
        gen.let_time_pass(ticks_after_making)

        assert gen.belonging_line_of("たいまつ") == f'  - "{_TORCH} ({left})'

    def test_torches_made_at_different_times_are_listed_apart(self, mine_village: WorldDesign) -> None:
        """たいまつを作って 12 tick 後にもう 1 本作ると、「x2」にまとめず、「半分ほど」の行と「まだ十分に燃えている」の行に分ける。"""
        gen = _Gen(mine_village, "smithy")
        gen.chooses("interact", **_MAKE_TORCH)
        gen.let_time_pass(12)
        gen.chooses("interact", **_MAKE_TORCH)

        assert gen.belonging_lines_of("たいまつ") == [
            f'  - "{_TORCH} (半分ほど)',
            f'  - "{_TORCH} (まだ十分に燃えている)',
        ]


class TestOilIsNotAddedWhileTheFlameRemains:
    """カンテラの灯が残っているあいだに「油を足して灯す」を選ぶと、理由つきで断られ、油も灯も増減しないことを保証する。"""

    def test_lighting_again_while_lit_is_refused_with_the_reason(self, mine_village: WorldDesign) -> None:
        """灯を 1 つ持ったまま油を足そうとすると、「まだ灯が残っていて」の理由で断られ、油は 2 つ、灯は 1 つのまま。"""
        gen = _Gen(mine_village, "company_office")
        gen.chooses("interact", **_LIGHT_LAMP)

        reply = gen.chooses("interact", **_LIGHT_LAMP)

        assert isinstance(reply, ActionRefused)
        assert "カンテラにはまだ灯が残っていて、油を足せなかった。" in str(reply.refusal.text)
        assert (gen.count_of("lamp_oil"), gen.count_of("lamp_flame")) == (Count(2), Count(1))

    def test_without_a_flame_the_lamp_is_lit_with_one_oil(self, mine_village: WorldDesign) -> None:
        """灯を持っていないときは、油を 1 つ使って灯が 1 つ手に入る。"""
        gen = _Gen(mine_village, "company_office")

        reply = gen.chooses("interact", **_LIGHT_LAMP)

        assert isinstance(reply, ActionDone)
        assert (gen.count_of("lamp_oil"), gen.count_of("lamp_flame")) == (Count(2), Count(1))
