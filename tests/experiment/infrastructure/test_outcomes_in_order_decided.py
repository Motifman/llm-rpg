from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.experiment.infrastructure.game_world_play import _register_world_reactions
from ai_rpg_world.experiment.infrastructure.game_world_run import _outcomes_decided
from ai_rpg_world.experiment.infrastructure.outcomes_in_order_decided import OutcomesInOrderDecided
from ai_rpg_world.experiment.infrastructure.recorded_end_state import EndOfPerson, Fate, with_who_left_early
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_value import FlagValue
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.value_object import Count, ObjectId, PersonId, SpotId, WorldId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.application.test_station_drill_v2 import (
    _AOI,
    _CREW,
    _FREEZE,
    _HAGI,
    _JIN,
    _KEEPERS,
    _KUZE,
    _MORI,
    _PRESS,
    _SENA,
    _SIXTEEN_CHECKS,
    _ejects,
    _Station,
    _struck_down,
)

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_AT = DesignLocation("test", "test", "test")


def _fates(scope: CommandScope, outcomes: OutcomesInOrderDecided) -> dict[str, Fate]:
    """世界が終わった run を画面が読むときの、人ごとの終わり。死んだ人は入れない。"""
    assert scope.run(lambda session: session.ending().has_ended())
    rows = [row for row in _outcomes_decided(outcomes.decided) if row["outcome_id"] is not None]
    last_tick = scope.run(lambda session: session.clock().now().value)
    ends = {
        row["person"]: EndOfPerson(fate=Fate.REACHED_AN_OUTCOME_ALIVE, outcome_id=row["outcome_id"], died_in_round=None)
        for row in rows
    }
    ending = {"outcome": "WORLD_ENDED", "last_tick": last_tick, "outcomes_decided": rows}
    return {person: end.fate for person, end in with_who_left_early(ends, [ending], {}).items()}


@pytest.fixture
def station() -> _Station:
    return _Station(load_scenario(_SCENARIOS / "station_drill_v2.yaml").design)


@pytest.fixture
def outcomes(station: _Station) -> OutcomesInOrderDecided:
    receiver = OutcomesInOrderDecided()
    station._distributor.register_receiver(receiver)
    return receiver


class TestStationDrillEndings:
    """観測所の点検 v2 のどの終わり方でも、最後までいた人は勝った側も負けた側も「生きて終わった」、先に追放された人は「途中で世界を離れた」になることを保証する。"""

    def test_checks_completed(self, station: _Station, outcomes: OutcomesInOrderDecided) -> None:
        """点検が揃うと、勝ったクルー 6 人と負けたインポスター 2 人の全員が最後までいた人になる。"""
        for person, spot, target, how, _ in _SIXTEEN_CHECKS[:12]:
            station.checks_three_times(PersonId(person or "mori"), spot, target, how)

        assert _fates(station.scope, outcomes) == dict.fromkeys((*_CREW, *_KEEPERS), Fate.REACHED_AN_OUTCOME_ALIVE)

    def test_fuel_frozen(self, station: _Station, outcomes: OutcomesInOrderDecided) -> None:
        """燃料が凍りきると、負けたクルーと勝ったインポスターの全員が最後までいた人になる。"""
        station.uses_terminal(_KUZE, _FREEZE)
        station.tick(9)

        assert _fates(station.scope, outcomes) == dict.fromkeys((*_CREW, *_KEEPERS), Fate.REACHED_AN_OUTCOME_ALIVE)

    def test_crew_outnumbered(self, station: _Station, outcomes: OutcomesInOrderDecided) -> None:
        """クルーが 4 人死んで同じ数になると、残ったクルー 2 人とインポスター 2 人が最後までいた人になる。"""
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA, "machine_room")
        station.tick(14)
        _struck_down(station, _KUZE, _AOI)
        _struck_down(station, _JIN, _HAGI, "machine_room")

        assert _fates(station.scope, outcomes) == dict.fromkeys(
            ("yura", "saki", *_KEEPERS), Fate.REACHED_AN_OUTCOME_ALIVE
        )

    def test_last_keeper_ejected_by_ballots(self, station: _Station, outcomes: OutcomesInOrderDecided) -> None:
        """最後の票でクゼが追放されて世界が終わると、勝ったクルーは最後までいた人、同じ巡りに追放されたクゼと、前に追放されたジンは途中で離れた人になる。"""
        _ejects(station, _JIN, _MORI)
        station.tick(6)
        _ejects(station, _KUZE, _SENA)

        assert _fates(station.scope, outcomes) == {
            **dict.fromkeys(_CREW, Fate.REACHED_AN_OUTCOME_ALIVE),
            **dict.fromkeys(_KEEPERS, Fate.LEFT_BEFORE_THE_END),
        }

    def test_last_keeper_ejected_as_the_meeting_lapses(
        self, station: _Station, outcomes: OutcomesInOrderDecided
    ) -> None:
        """誰も話さず票が締まると、クゼの追放とクルーの勝ちが 1 つの確定に入る。それでも、クゼは途中で離れた人になる。"""
        _ejects(station, _JIN, _MORI)
        station.tick(6)
        station.chooses(_SENA, "interact", **_PRESS)
        station.votes_for(_MORI, _KUZE)
        station.tick(3)

        assert _fates(station.scope, outcomes) == {
            **dict.fromkeys(_CREW, Fate.REACHED_AN_OUTCOME_ALIVE),
            **dict.fromkeys(_KEEPERS, Fate.LEFT_BEFORE_THE_END),
        }


class _World:
    """本物のシナリオを開き、run と同じ反応と、結末の受け手を登録する。"""

    def __init__(self, scenario: str) -> None:
        self.design = load_scenario(_SCENARIOS / f"{scenario}.yaml").design
        world = WorldId("world")
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=world,
            scenario=scenario,
            scenario_hash=scenario,
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=world, design=self.design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.outcomes = OutcomesInOrderDecided()
        distributor.register_receiver(self.outcomes)
        _register_world_reactions(distributor, self.scope, self.design)

    def put(self, person: str, spot: str, section: str | None = None) -> None:
        def work(session: WorldSession) -> None:
            whereabouts, now = session.aggregates().whereabouts(), session.clock().now()
            whereabouts.teleport(PersonBody(PersonId(person)), self.design.nouns.spot_of(SpotId(spot)), now)
            if section is not None:
                whereabouts.enter_section(
                    PersonBody(PersonId(person)), self.design.nouns.section(section, _AT), frozenset()
                )

        self.scope.run(work)

    def raise_flag(self, flag: str) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .flags()
                .raise_flag(self.design.nouns.flag(flag, _AT), WorldTimePassing(session.clock().now()))
            )
        )

    def light_the_signal(self) -> None:
        platform = self.design.nouns.object_of(ObjectId("signal_platform"))
        keys = {key.key.value: key for key in platform.state_keys}

        def work(session: WorldSession) -> None:
            state = session.aggregates().object_state(platform.object_id)
            state.set(keys["lit"], FlagValue(True), session.clock().now())
            state.add_to_count(keys["fuel"], Count(50))

        self.scope.run(work)

    def skip_time_until(self, tick: int) -> None:
        """暮らしも出来事も起こさずに、時計だけを進める。"""

        def work(session: WorldSession) -> None:
            while session.clock().now().value < tick:
                session.clock().advance(session.facts().day_night())

        self.scope.run(work)

    def pass_time_until(self, tick: int) -> None:
        while self.scope.run(lambda session: session.clock().now().value) < tick:
            AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())


class TestMineVillageLift:
    """廃坑の山村 v2 の昇降機のように、1 つの出来事で助かる人と取り残される人が決まる終わり方を保証する。"""

    def test_rescued_and_stranded_people_were_both_there_at_the_end(self) -> None:
        """籠にハルだけを乗せて昇降機が上がると、救出されたハルも、取り残された 3 人も「生きて終わった」になる。"""
        village = _World("mine_village_v2")
        [cage] = [section for section in village.design.nouns.all_sections() if section.section_id.value == "cage"]
        village.put("haru", cage.spot_id.value, "cage")
        village.raise_flag("lift_departed")

        village.pass_time_until(1)

        assert len({row["outcome_id"] for row in _outcomes_decided(village.outcomes.decided)}) == 2
        assert _fates(village.scope, village.outcomes) == dict.fromkeys(
            ("haru", "mio", "gen", "sayo"), Fate.REACHED_AN_OUTCOME_ALIVE
        )


class TestSurvivalIslandRescues:
    """無人島 v5 のように、人によって違う日に助かる終わり方を保証する。"""

    def _signal_seen_by_the_first_ship(self) -> _World:
        """アダが山頂にいて狼煙が燃えたまま、1 隻目の船が現れる直前まで来た島。アダは 1 隻目に助けられる。"""
        island = _World("survival_island_v5_coop")
        island.skip_time_until(143)
        island.put("ada", "summit")
        island.light_the_signal()
        island.pass_time_until(150)
        assert [one.decided.person.value for one in island.outcomes.decided] == ["ada"]
        return island

    def test_rescued_on_different_days(self) -> None:
        """1 隻目で助かったアダは途中で離れた人、次の日の船で一緒に助かって島が空になった 3 人は最後までいた人になる。どちらも同じ「助かった」結末でも分かれる。"""
        island = self._signal_seen_by_the_first_ship()
        island.skip_time_until(191)
        for person in ("noah", "rio", "kai"):
            island.put(person, "summit")
        island.pass_time_until(204)

        assert _fates(island.scope, island.outcomes) == {
            "ada": Fate.LEFT_BEFORE_THE_END,
            **dict.fromkeys(("noah", "rio", "kai"), Fate.REACHED_AN_OUTCOME_ALIVE),
        }

    def test_stranded_after_the_last_ship(self) -> None:
        """船で助かったアダは途中で離れた人、最後の期限まで島に残って取り残された 3 人は最後までいた人になる。"""
        island = self._signal_seen_by_the_first_ship()
        island.skip_time_until(215)
        island.pass_time_until(216)

        assert _fates(island.scope, island.outcomes) == {
            "ada": Fate.LEFT_BEFORE_THE_END,
            **dict.fromkeys(("noah", "rio", "kai"), Fate.REACHED_AN_OUTCOME_ALIVE),
        }
