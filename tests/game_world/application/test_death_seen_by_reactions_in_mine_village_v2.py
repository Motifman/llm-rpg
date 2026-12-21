"""廃坑の山村 v2 で、死んだのと同じ時間の経過の落ち着かせで動く作者の出来事から、死んだ人の結末が Died に見えることを保証する (#2444)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.experiment.infrastructure.game_world_play import _register_world_reactions
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person import DeclaredOutcome, Died, WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, FlagId, PersonId, WorldId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_HARU = PersonId("haru")
_OTHERS = ("mio", "gen", "sayo")


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _MineVillage:
    """廃坑の山村 v2 を開き、run と同じく死・段階・投票への反応を登録する。"""

    def __init__(self, design: WorldDesign) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, self.distributor)
        _register_world_reactions(self.distributor, self.scope, design)
        self.design = design

    def haru_falls_and_waits_out_the_grace_but_one_tick(self) -> None:
        def work(session: WorldSession) -> None:
            facts = session.facts()
            session.aggregates().vitals(_HARU).take_damage(
                Damage(10_000), facts.now(), WorldHappening(), happened=UNWATCHED
            )
            # 猶予が尽きる 1 tick 前まで、ほかに何も起こさずに時計だけ進める
            for _ in range(facts.rules().death.grace.value - 1):
                session.clock().advance(facts.day_night())

        self.scope.run(work)

    def lift_departs_without_settling(self) -> None:
        [lift_departed] = [flag for flag in self.design.nouns.all_flags() if flag.flag_id == FlagId("lift_departed")]
        self.scope.run(
            lambda session: (
                session.aggregates().flags().raise_flag(lift_departed, WorldTimePassing(session.clock().now()))
            )
        )

    def pass_time(self) -> None:
        AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def outcome_of(self, person: str) -> str:
        outcome = self.scope.run(lambda session: session.facts().outcomes().outcome_of(PersonId(person)))
        if isinstance(outcome, DeclaredOutcome):
            return outcome.outcome.outcome_id.value
        return "died" if isinstance(outcome, Died) else "undecided"

    def has_ended(self) -> bool:
        return self.scope.run(lambda session: session.ending().has_ended())


class TestDeathSeenByReactionsInTheSameTimePassage:
    """死んだのと同じ時間の経過で動く作者の出来事が、死者を `not outcome_is died` で除けることを保証する。"""

    def test_haru_dying_as_the_lift_leaves_is_dead_not_stranded(self, mine_village: WorldDesign) -> None:
        """坑道で倒れたハルの猶予が尽きる時間の経過で籠が上がった (lift_leaves が動く) とき、ハルの結末は「取り残された」ではなく Died になり、籠の外の 3 人は「取り残された」になり、断られた反応は無く、その時間の経過で世界が終わる。"""
        village = _MineVillage(mine_village)
        village.haru_falls_and_waits_out_the_grace_but_one_tick()
        village.lift_departs_without_settling()

        village.pass_time()

        assert {person: village.outcome_of(person) for person in ("haru", *_OTHERS)} == {
            "haru": "died",
            "mio": "stranded",
            "gen": "stranded",
            "sayo": "stranded",
        }
        assert village.distributor.refused_handlers == {}
        assert village.has_ended()
