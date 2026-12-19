"""DescribeScene が、世界の状態 (隣の場所の明るさ、通路の状態) から、見通せる通路の向こうの人を場面に出すことを保証する (#2040)。

広間のアリスから、扉の向こうの居間にいるボブが見えるかを、居間の明るさと扉の状態を変えて確かめる。
"""

from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration, SpotDeclaration
from ai_rpg_world.game_world.domain.declaration.spot.passage_declaration import PassageStateDeclaration
from ai_rpg_world.game_world.domain.effect.spot_and_passage_effects import ChangePassageStateEffect
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.sound import SoundLoss
from ai_rpg_world.game_world.domain.value_object import DisplayName, PassageStateName, PersonId, WorldId
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.world_design_for_tests import character, compose_world, nouns, passage, spot

_WORLD = WorldId("next_spot_world")
_ALICE = PersonId("alice")
_OPEN = PassageStateName("open")
_SHUT = PassageStateName("shut")
_DOOR_LINE = '  - "door の通路" → "parlor"'


def _door() -> PassageDeclaration:
    return replace(
        passage("door", ("hall", "parlor")),
        states=(
            PassageStateDeclaration(_OPEN, DisplayName("開いている"), True, SoundLoss(0), see_through=True),
            PassageStateDeclaration(_SHUT, DisplayName("閉じている"), False, SoundLoss(20), see_through=False),
        ),
        initial_state=_OPEN,
    )


def _lit(name: str, lighting: Lighting) -> SpotDeclaration:
    declared = spot(name)
    return replace(declared, atmosphere=replace(declared.atmosphere, lighting=lighting))


class _House:
    def __init__(self, parlor: Lighting = Lighting.BRIGHT, bob_at: str = "parlor") -> None:
        self.door = _door()
        self.design = compose_world(
            nouns(
                spots=(spot("hall"), _lit("parlor", parlor), spot("attic")),
                passages=(self.door,),
                characters=(character("alice", "hall"), character("bob", bob_at)),
            )
        )
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="s",
            scenario_hash="h",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        self.scope = CommandScope(store, CommittedEventsDistributor())

    def door_line(self) -> TextWithPeople:
        text = DescribeScene(self.scope, self.design)(DescribeSceneCommand(_ALICE)).here
        assert text is not None
        written = text.text if isinstance(text.text, TextWithPeople) else TextWithPeople(template=text.text, people={})
        [line] = [line for line in written.template.splitlines() if line.startswith(_DOOR_LINE)]
        return TextWithPeople(template=line, people=written.people)

    def shut_the_door(self) -> None:
        def shut(session) -> None:  # type: ignore[no-untyped-def]
            facts = session.facts()
            ChangePassageStateEffect(self.door, _SHUT).apply(facts, session.aggregates(), None)  # type: ignore[arg-type]

        self.scope.run(shut)

    def candidates(self) -> tuple[object, ...]:
        return tuple(
            offered.attempt
            for offered in ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(_ALICE)).actions
        )


class TestNextSpotInTheScene:
    """広間のアリスの【現在地と周囲】に、扉の向こうの居間のボブがどう出るかを保証する。"""

    def test_bob_in_a_bright_parlor_is_named(self) -> None:
        """居間が明るく扉が開いていると、扉の行にボブが「parlorに、{人}の姿が見える」と、名前の穴で出る。"""
        line = _House(Lighting.BRIGHT).door_line()

        assert line.template == f"{_DOOR_LINE}（通行可）  parlorに、{{person_1}}の姿が見える"
        assert [p.appearance for p in line.people.values()] == ["bob の見た目"]

    def test_bob_in_a_dusky_parlor_is_a_shape(self) -> None:
        """居間が薄暗いと、ボブは名前でなく「parlorの薄暗がりに、人影が 1 つ見える」と出る。"""
        line = _House(Lighting.DUSKY).door_line()

        assert line == TextWithPeople(
            template=f"{_DOOR_LINE}（通行可）  parlorの薄暗がりに、人影が 1 つ見える", people={}
        )

    def test_bob_in_a_dark_parlor_is_not_shown(self) -> None:
        """居間が暗いと、扉の行は通路と行き先だけで、ボブは出ない。"""
        line = _House(Lighting.DARK).door_line()

        assert line == TextWithPeople(template=f"{_DOOR_LINE}（通行可）", people={})

    def test_shutting_the_door_hides_bob(self) -> None:
        """扉を閉める効果を当てると、明るい居間のボブも扉の行から消え、扉は「通行不可 — 閉じている」になる。"""
        house = _House(Lighting.BRIGHT)

        house.shut_the_door()

        assert house.door_line() == TextWithPeople(template=f"{_DOOR_LINE}（通行不可 — 閉じている）", people={})

    def test_bob_seen_next_door_is_not_a_target_of_any_action(self) -> None:
        """扉の向こうに見えているボブは、行為の対象の候補を増やさない。居間にいても、扉の無い屋根裏にいても候補は同じ。"""
        seen_next_door = _House(Lighting.BRIGHT, bob_at="parlor")
        out_of_sight = _House(Lighting.BRIGHT, bob_at="attic")
        in_the_hall = _House(Lighting.BRIGHT, bob_at="hall")

        assert seen_next_door.candidates() == out_of_sight.candidates()
        assert in_the_hall.candidates() != out_of_sight.candidates()
