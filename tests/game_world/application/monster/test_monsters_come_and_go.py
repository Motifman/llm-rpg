"""present_while を書いた湧きの獣が、条件の成り立つあいだだけ世界にいることを、夜の沼の小さな世界で、時間を進める手順 (AcceptWorldTimePassage) を通して保証する。"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import TypeVar

import pytest

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.monster.handlers.note_monster_kill_handler import NoteMonsterKillHandler
from ai_rpg_world.game_world.application.monster.note_monster_kill import NoteMonsterKill
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.declaration.progress.flag_declaration import FlagDeclaration
from ai_rpg_world.game_world.domain.lighting import Lighting, LightingConditions
from ai_rpg_world.game_world.domain.monster import Chasing, MonsterDiedEvent, Resting
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    FlagId,
    HitPoints,
    MonsterId,
    MonsterSpawnId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, NotAtSpot, PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.swamp_at_night import SWAMP_AT_NIGHT, swamp_at_night
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_Read = TypeVar("_Read")
_WORLD = WorldId("swamp")
_HARU, _MIO = PersonId("haru"), PersonId("mio")
_SWAMP, _SHORE = SpotId("swamp"), SpotId("shore")
_NIGHT_SNAKE = MonsterSpawnId("night_snake")
_DUSKY_OUTDOORS = SWAMP_AT_NIGHT.replace(
    "葦の茂る浅い沼。\n    atmosphere: { lighting: bright }",
    "葦の茂る浅い沼。\n    atmosphere: { lighting: dusky, outdoor: true }",
)
_LIGHTENS_WITH_THE_DAY = _DUSKY_OUTDOORS.replace("begins_at: 2, dark: false", "begins_at: 2, dark: true")
_LIGHTENS_WITH_THE_WEATHER = _DUSKY_OUTDOORS.replace(
    "weather: null",
    "weather: { initial: fog, changes: { ticks: 5, transitions: { fog: { clear: 1 } } }, obscuring: [fog] }",
)
_LIGHTENS_WITH_A_LAMP = (
    _DUSKY_OUTDOORS.replace("lighting: dusky", "lighting: dark")
    + """happenings:
  lamp_is_lit:
    condition: { tick_at_least: 5 }
    once: true
    effect: { change_atmosphere: { spot: swamp, lighting: dusky } }
"""
)
_IN_THE_BLACKOUT = (
    SWAMP_AT_NIGHT.replace("time_of_day_is: night", "flag_is_raised: blackout")
    + """flags:
  blackout: { initially_raised: true }
"""
)
_FIRST, _SECOND = MonsterId("night_snake_1"), MonsterId("night_snake_2")


def _lit(scenario: str, lighting: str) -> str:
    swamp = "葦の茂る浅い沼。\n    atmosphere: { lighting: "
    return scenario.replace(f"{swamp}bright }}", f"{swamp}{lighting} }}")


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[str]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        body = observation.body
        text = body.template if isinstance(body, TextWithPeople) else body
        self.by_person.setdefault(person, []).append(text)


class _Swamp:
    def __init__(self, root: Path, scenario: str = SWAMP_AT_NIGHT) -> None:
        self._path = root / "world.sqlite"
        self.design = load_scenario(swamp_at_night(root, scenario)).design
        self.random = SeedableRandomSource(0)
        self._store = SqliteWorldStore.create(
            self._path,
            world_id=_WORLD,
            scenario="swamp",
            scenario_hash="swamp",
            design=self.design,
            random=self.random,
        )
        OpenWorld(self._store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        self._wire()
        self._scope.run(self._name_people)

    @staticmethod
    def _name_people(session: WorldSession) -> None:
        session.people_register().name(_HARU, DisplayName("ハル"))
        session.people_register().name(_MIO, DisplayName("ミオ"))

    def _wire(self) -> None:
        distributor = CommittedEventsDistributor()
        self._scope = CommandScope(self._store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self._scope, self.design, DeliverPerception(self._scope, exit, PerceptionReportsReceived())
            )
        )
        distributor.register_handler(MonsterDiedEvent, NoteMonsterKillHandler(NoteMonsterKill(self._scope)))

    def reopen(self) -> None:
        self._store.close()
        self._store = SqliteWorldStore.open(
            self._path, scenario_hash="swamp", design=self.design, random=SeedableRandomSource(0)
        )
        self._wire()

    def pass_time(self, ticks: int = 1) -> None:
        for _ in range(ticks):
            AcceptWorldTimePassage(self._scope, self.design)(AcceptWorldTimePassageCommand())

    def read(self, work: Callable[[WorldSession], _Read]) -> _Read:
        return self._scope.run(work)

    def in_world(self) -> list[str]:
        return [monster.value for monster in self.read(lambda s: s.aggregates().monster_spawn_records().in_world())]

    def snake_rows(self) -> tuple[int, int]:
        """(獣の個体の行の数, 居場所に残る獣の数)。"""
        with closing(sqlite3.connect(self._path)) as connection:
            (rows,) = connection.execute("SELECT COUNT(*) FROM world_state WHERE kind = 'monster'").fetchone()
        bodies = self.read(
            lambda s: sum(
                isinstance(occupant, MonsterBody)
                for spot in (_SWAMP, _SHORE)
                for occupant in s.facts().whereabouts().occupants_at(self.design.nouns.spot_of(spot))
            )
        )
        return rows, bodies

    def strike(self, monster: MonsterId, amount: int, then_moving: tuple[PersonId, SpotId] | None = None) -> None:
        def struck(session: WorldSession) -> None:
            facts, happened = session.facts(), WhereItHappened.to(MonsterBody(monster), session.facts())
            session.aggregates().monster(monster).take_damage(Damage(amount), _HARU, facts.now(), happened=happened)
            if then_moving is not None:
                person, spot = then_moving
                there = self.design.nouns.spot_of(spot)
                session.aggregates().whereabouts().teleport(PersonBody(person), there, facts.now())

        self._scope.run(struck)

    def move(self, person: PersonId, spot: SpotId) -> None:
        self._scope.run(
            lambda s: (
                s.aggregates()
                .whereabouts()
                .teleport(PersonBody(person), self.design.nouns.spot_of(spot), s.facts().now())
            )
        )

    def walk(self, person: PersonId, start: SpotId, end: SpotId) -> None:
        def set_off(session: WorldSession) -> None:
            passages = session.facts().passages()
            allowed = frozenset(
                passage.passage_id for passage in self.design.nouns.all_passages() if passages.is_traversable(passage)
            )
            route = self.design.route(start, end, allowed)
            session.aggregates().whereabouts().start_travel(PersonBody(person), route)  # type: ignore[arg-type]

        self._scope.run(set_off)

    def act_on_light(self, lighting: Lighting, *, ending_blackout: bool) -> None:
        def act(session: WorldSession) -> None:
            swamp = self.design.nouns.spot_of(_SWAMP)
            atmospheres = session.aggregates().atmospheres()
            atmospheres.change(swamp, replace(atmospheres.atmosphere_of(swamp), lighting=lighting))
            if ending_blackout:
                blackout = FlagDeclaration(FlagId("blackout"), initially_raised=True)
                session.aggregates().flags().lower_flag(blackout, WorldTimePassing(session.facts().now()))

        self._scope.run(act)

    def hp_of(self, person: PersonId) -> int:
        return self.read(lambda s: s.facts().vitals(person).hp().current)

    def lighting_of(self, spot: SpotId) -> Lighting:
        return self.read(lambda s: LightingConditions.at(self.design.nouns.spot_of(spot), s.facts()).lighting())

    def forget(self) -> None:
        self.observations.by_person.clear()

    def told(self, person: PersonId) -> list[str]:
        return self.observations.by_person.get(person, [])


@pytest.fixture
def swamp(tmp_path: Path) -> _Swamp:
    return _Swamp(tmp_path)


class TestComingAndGoing:
    """獣が、条件が真に変わった tick にねぐらへ湧き、偽に変わった tick に世界から外れることを保証する。"""

    def test_snake_is_in_the_swamp_only_at_night(self, swamp: _Swamp) -> None:
        """夜 (tick 2-4) のあいだだけ大蛇が世界にいて、昼 (tick 0-1) と朝 (tick 5-7) にはいない。"""
        seen = [swamp.in_world()]
        for _ in range(7):
            swamp.pass_time()
            seen.append(swamp.in_world())

        assert seen == [[], [], ["night_snake_1"], ["night_snake_1"], ["night_snake_1"], [], [], []]

    def test_gone_snake_leaves_neither_its_row_nor_its_body(self, swamp: _Swamp) -> None:
        """夜には個体の行も居場所も 1 つあり、朝になると両方とも残らない。"""
        swamp.pass_time(2)
        at_night = swamp.snake_rows()
        swamp.pass_time(3)

        assert (at_night, swamp.snake_rows()) == ((1, 1), (0, 0))

    def test_snake_attacks_on_the_tick_it_comes(self, swamp: _Swamp) -> None:
        """沼に立つハルは、夜になって大蛇が湧いた tick 2 のうちに襲われ、HP が 5 減る。"""
        swamp.pass_time(1)
        before = swamp.hp_of(_HARU)
        swamp.pass_time(1)

        assert before - swamp.hp_of(_HARU) == 5

    def test_snake_gone_at_dawn_does_not_attack_on_that_tick(self, swamp: _Swamp) -> None:
        """ハルを襲い続けていた大蛇も、朝になった tick 5 には襲わずに消え、ハルの HP は減らない。"""
        swamp.pass_time(4)
        before = swamp.hp_of(_HARU)
        swamp.pass_time(1)

        assert before == swamp.hp_of(_HARU)

    def test_next_snake_is_another_one_with_full_hp_that_has_forgotten_its_prey(self, swamp: _Swamp) -> None:
        """夜に 15 の痛手を負った大蛇 (HP 5/20) は朝に消え、次の夜には続きの番号の別の個体が、HP 20/20 で沼に休んで湧く。"""
        swamp.pass_time(2)
        swamp.strike(_FIRST, 15)
        chasing = swamp.read(lambda s: s.facts().monster(_FIRST).state())
        for person in (_HARU, _MIO):
            swamp.read(
                lambda s, person=person: (
                    s.aggregates()
                    .vitals(person)
                    .take_damage(Damage(100), WorldTick(2), WorldHappening(), happened=UNWATCHED)
                )
            )
        swamp.pass_time(8)

        assert chasing == Chasing(_HARU)
        assert swamp.in_world() == ["night_snake_2"]
        assert swamp.read(
            lambda s: (
                s.facts().monster(_SECOND).health(),
                s.facts().monster(_SECOND).state(),
                s.facts().whereabouts().spot_of(MonsterBody(_SECOND)),
            )
        ) == (HitPoints(20, 20), Resting(), _SWAMP)

    def test_every_monster_of_the_spawn_comes_and_goes(self, tmp_path: Path) -> None:
        """2 匹の湧きは、夜に 2 匹とも湧き、朝に 2 匹とも消える。"""
        swamp = _Swamp(tmp_path, SWAMP_AT_NIGHT.replace("count: 1", "count: 2"))

        swamp.pass_time(2)
        at_night = swamp.in_world()
        swamp.pass_time(3)

        assert (at_night, swamp.in_world()) == (["night_snake_1", "night_snake_2"], [])


class TestLeavingFromElsewhere:
    """ねぐらを離れた獣も、条件が外れた tick に、いる所から消えることを保証する。"""

    def test_snake_that_chased_someone_out_is_gone_at_dawn(self, swamp: _Swamp) -> None:
        """岸辺へ逃げたハルを追って岸辺に来た大蛇も、朝になった tick に消える。"""
        swamp.pass_time(2)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(2)
        followed_to = swamp.read(lambda s: s.facts().whereabouts().spot_of(MonsterBody(_FIRST)))
        swamp.pass_time(1)

        assert (followed_to, swamp.in_world(), swamp.snake_rows()) == (_SHORE, [], (0, 0))

    def test_snake_arriving_on_the_tick_it_goes_is_gone(self, swamp: _Swamp) -> None:
        """夜の最後の tick に岸辺へ歩き出し、朝になった tick に着く大蛇は、着いて消える。時間を進める手順は止まらない。"""
        swamp.pass_time(3)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(1)
        on_the_way = swamp.read(lambda s: s.facts().whereabouts().spot_of(MonsterBody(_FIRST)))
        swamp.pass_time(1)

        assert (on_the_way, swamp.in_world()) == (NotAtSpot(), [])


class TestKilledMonsters:
    """倒された獣が、条件の成り立つあいだは死骸のまま湧かず、条件が外れて戻ると湧き直すことを保証する。"""

    def test_killed_snake_stays_dead_for_the_night_and_comes_back_the_next(self, swamp: _Swamp) -> None:
        """夜の tick 2 に倒した大蛇は、その夜は死骸のまま新しい個体は湧かず、朝に死骸も消え、次の夜に 2 匹目が湧く。"""
        swamp.pass_time(2)
        swamp.strike(_FIRST, 20)
        swamp.pass_time(2)
        that_night = swamp.in_world(), swamp.read(lambda s: s.facts().monster(_FIRST).is_dead())
        swamp.pass_time(1)
        morning = swamp.in_world()
        swamp.pass_time(5)

        assert (that_night, morning, swamp.in_world()) == ((["night_snake_1"], True), [], ["night_snake_2"])

    def test_spawn_killed_on_two_nights_is_noted_twice_and_stays_killed(self, swamp: _Swamp) -> None:
        """2 晩続けて倒すと倒された記録は別の個体の 2 件になり、朝に大蛇が消えても湧きは倒されたと答える。"""
        swamp.pass_time(2)
        swamp.strike(_FIRST, 20)
        swamp.pass_time(8)
        swamp.strike(_SECOND, 20)
        swamp.pass_time(3)

        records = swamp.read(lambda s: s.aggregates().monster_spawn_records())
        assert [kill.monster for kill in records.memento().kills] == [_FIRST, _SECOND]
        assert records.was_killed(_NIGHT_SNAKE) is True


class TestWhenItIsChecked:
    """条件を、世界の始まりと時間が進むときだけ確かめることを保証する。"""

    def test_condition_true_at_the_start_brings_it_in_when_the_world_opens(self, tmp_path: Path) -> None:
        """昼にいる大蛇なら、時間が進む前の、世界の始まり (tick 0) から沼にいる。"""
        swamp = _Swamp(tmp_path, SWAMP_AT_NIGHT.replace("time_of_day_is: night", "time_of_day_is: noon"))

        assert swamp.in_world() == ["night_snake_1"]

    def test_flag_raised_by_a_happening_takes_effect_on_the_next_tick(self, tmp_path: Path) -> None:
        """停電の旗が上がっているあいだだけいる獣は、出来事が旗を上げた tick 1 にはまだ湧かず、次に時間が進んだ tick 2 に湧く。"""
        scenario = (
            SWAMP_AT_NIGHT.replace("time_of_day_is: night", "flag_is_raised: blackout")
            + """flags:
  blackout: {}
happenings:
  power_fails: { condition: { tick_at_least: 1 }, once: true, effect: { raise_flag: blackout } }
"""
        )
        swamp = _Swamp(tmp_path, scenario)

        swamp.pass_time(1)
        when_raised = swamp.in_world()
        swamp.pass_time(1)

        assert (when_raised, swamp.in_world()) == ([], ["night_snake_1"])


class TestReopening:
    """止めて開き直しても、いる・いないと番号が変わらないことを保証する。"""

    def test_reopened_world_neither_adds_nor_loses_snakes(self, swamp: _Swamp) -> None:
        """夜に開き直しても大蛇は同じ 1 匹のままで、朝に開き直してもいないまま、次の夜は続きの番号の 2 匹目が湧く。"""
        swamp.pass_time(3)
        swamp.reopen()
        reopened_at_night = swamp.in_world()
        swamp.pass_time(1)
        later_that_night = swamp.in_world()
        swamp.pass_time(1)
        swamp.reopen()
        reopened_in_the_morning = swamp.in_world()
        swamp.pass_time(5)

        assert (reopened_at_night, later_that_night, reopened_in_the_morning, swamp.in_world()) == (
            ["night_snake_1"],
            ["night_snake_1"],
            [],
            ["night_snake_2"],
        )


class TestBeingTold:
    """獣が湧いたこと・消えたことが、同じ場所の人に、方角を言わない文で届くことを保証する。"""

    def test_one_in_the_swamp_is_told_it_came_and_then_that_it_attacked(self, swamp: _Swamp) -> None:
        """夜になった tick に、沼のハルには「大蛇が姿を現した。」のあとに「大蛇に襲われた。」が届き、来た方角を言う文は届かない。"""
        swamp.pass_time(1)
        swamp.forget()
        swamp.pass_time(1)

        told = swamp.told(_HARU)
        assert [text for text in told if "大蛇" in text] == ["大蛇が姿を現した。", "大蛇に襲われた。"]

    def test_one_in_the_swamp_is_told_it_is_gone(self, swamp: _Swamp) -> None:
        """朝になった tick に、沼のハルには「大蛇の姿が見えなくなった。」だけが大蛇のこととして届く。"""
        swamp.pass_time(4)
        swamp.forget()
        swamp.pass_time(1)

        assert [text for text in swamp.told(_HARU) if "大蛇" in text] == ["大蛇の姿が見えなくなった。"]

    @pytest.mark.parametrize(
        ("amount", "text"), [(1, "大蛇が身を翻した。"), (999, "大蛇が地に崩れ落ち、動かなくなった。")]
    )
    def test_one_struck_is_told_where_it_was_struck_though_the_witness_is_moved_in_the_same_commit(
        self, tmp_path: Path, amount: int, text: str
    ) -> None:
        """沼で打たれた大蛇が逃げ出すか死ぬのと同じ確定で、見ていたハルが岸辺へ移されても、その文はハルに届き、岸辺のミオには届かない。"""
        swamp = _Swamp(tmp_path, SWAMP_AT_NIGHT.replace("flees_below: never", "flees_below: 1.0"))
        swamp.pass_time(2)
        swamp.forget()

        swamp.strike(_FIRST, amount, then_moving=(_HARU, _SHORE))

        assert (swamp.told(_HARU).count(text), swamp.told(_MIO)) == (1, [])

    def test_one_on_the_shore_is_told_neither(self, swamp: _Swamp) -> None:
        """隣の岸辺にいるミオには、大蛇が湧いたことも消えたことも届かない。夜のあいだに人が沼にいなければ音も無い。"""
        swamp.move(_HARU, _SHORE)
        swamp.forget()
        swamp.pass_time(6)

        assert swamp.told(_MIO) == ["夜になった。", "朝になった。"]

    def test_it_is_told_gone_where_it_was_not_at_its_den(self, swamp: _Swamp) -> None:
        """岸辺まで人を追った大蛇が朝に消えると、岸辺のミオに「大蛇の姿が見えなくなった。」が届き、沼に戻ったハルには届かない。"""
        swamp.pass_time(2)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(2)
        swamp.move(_HARU, _SWAMP)
        swamp.forget()
        swamp.pass_time(1)

        gone = "大蛇の姿が見えなくなった。"
        assert (gone in swamp.told(_MIO), gone in swamp.told(_HARU)) == (True, False)

    def test_one_arriving_as_it_goes_is_told_arriving_then_gone(self, swamp: _Swamp) -> None:
        """朝になった tick に岸辺へ着いた大蛇は、岸辺のミオに、沼の方から現れた文と、姿が見えなくなった文の順に届く。"""
        swamp.pass_time(3)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(1)
        swamp.forget()
        swamp.pass_time(1)

        assert [text for text in swamp.told(_MIO) if "大蛇" in text] == [
            "大蛇が「沼」の方から現れた。",
            "大蛇の姿が見えなくなった。",
        ]

    def test_one_vanishing_on_the_way_is_told_to_no_one(self, tmp_path: Path) -> None:
        """ハルを追って 2 tick かかる小道を歩く途中で朝を迎えた大蛇が消えても、岸辺のミオと、沼に戻されたハルに、姿が見えなくなった文は届かない。"""
        swamp = _Swamp(tmp_path, SWAMP_AT_NIGHT.replace("travel_ticks: 1", "travel_ticks: 2"))
        swamp.pass_time(3)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(1)
        on_the_way = swamp.read(lambda s: s.facts().whereabouts().spot_of(MonsterBody(_FIRST)))
        swamp.move(_HARU, _SWAMP)
        swamp.forget()
        swamp.pass_time(1)

        assert (on_the_way, swamp.in_world()) == (NotAtSpot(), [])
        assert not [text for text in (*swamp.told(_HARU), *swamp.told(_MIO)) if "見えなくなった" in text]

    def test_dark_swamp_tells_only_that_something_came_and_went(self, tmp_path: Path) -> None:
        """夜が暗い沼では、湧いたとき「暗がりに、何かが姿を現した。」、消えたとき「暗がりから、何かの気配が消えた。」が届き、大蛇とは分からない。"""
        swamp = _Swamp(
            tmp_path,
            SWAMP_AT_NIGHT.replace(
                "葦の茂る浅い沼。\n    atmosphere: { lighting: bright }",
                "葦の茂る浅い沼。\n    atmosphere: { lighting: dark }",
            ),
        )
        swamp.pass_time(5)

        told = swamp.told(_HARU)
        assert "暗がりに、何かが姿を現した。" in told
        assert "暗がりから、何かの気配が消えた。" in told
        assert not [text for text in told if "大蛇" in text]

    @pytest.mark.parametrize(
        "scenario",
        [_LIGHTENS_WITH_THE_DAY, _LIGHTENS_WITH_THE_WEATHER, _LIGHTENS_WITH_A_LAMP],
        ids=["time_of_day", "weather", "happening"],
    )
    def test_one_never_made_out_in_the_dark_is_not_named_when_it_goes_as_it_lightens(
        self, tmp_path: Path, scenario: str
    ) -> None:
        """暗くて正体の分からなかった獣が、沼の明るくなる tick に消えると、明るくなった理由が時間帯・天候・同じ tick の出来事のどれでも、届くのは「暗がりから、何かの気配が消えた。」で、名前は一度も出ない。"""
        swamp = _Swamp(tmp_path, scenario)
        swamp.pass_time(4)
        before = swamp.lighting_of(_SWAMP)
        swamp.pass_time(1)

        told = swamp.told(_HARU)
        assert (before, swamp.lighting_of(_SWAMP)) == (Lighting.DARK, Lighting.DUSKY)
        assert "暗闇から何かに襲われた。" in told
        assert [text for text in told if "消えた" in text] == ["暗がりから、何かの気配が消えた。"]
        assert not [text for text in told if "大蛇" in text]

    def test_one_seen_in_the_light_is_named_when_it_goes_as_it_darkens(self, tmp_path: Path) -> None:
        """明るいあいだ見えていた獣が、場所の暗くなる tick に消えると、「大蛇の姿が見えなくなった。」と名前で届く。"""
        darkens = _DUSKY_OUTDOORS.replace("begins_at: 5, dark: false", "begins_at: 5, dark: true")
        swamp = _Swamp(tmp_path, darkens)
        swamp.pass_time(4)
        before = swamp.lighting_of(_SWAMP)
        swamp.pass_time(1)

        assert (before, swamp.lighting_of(_SWAMP)) == (Lighting.DUSKY, Lighting.DARK)
        assert "大蛇の姿が見えなくなった。" in swamp.told(_HARU)

    @pytest.mark.parametrize("passed", [0, 2], ids=["just_after_the_world_opens", "after_two_ticks"])
    @pytest.mark.parametrize("reopened", [False, True], ids=["going_on", "reopened"])
    @pytest.mark.parametrize(
        ("lit", "becomes", "told"),
        [
            ("dark", Lighting.BRIGHT, "暗がりから、何かの気配が消えた。"),
            ("bright", Lighting.DARK, "大蛇の姿が見えなくなった。"),
        ],
        ids=["lightened", "darkened"],
    )
    def test_light_changed_by_the_act_that_ends_the_condition_does_not_choose_the_text(
        self, tmp_path: Path, passed: int, reopened: bool, lit: str, becomes: Lighting, told: str
    ) -> None:
        """1 つの行為が沼の明るさを変え、獣のいる条件も外すと、次の tick に届く消えた文は、行為の前の明るさで決まる。世界の始まりの直後でも、2 tick たったあとでも、行為の前に止めて開き直していても変わらない。"""
        swamp = _Swamp(tmp_path, _lit(_IN_THE_BLACKOUT, lit))
        swamp.pass_time(passed)
        if reopened:
            swamp.reopen()
        swamp.act_on_light(becomes, ending_blackout=True)
        swamp.forget()
        swamp.pass_time(1)

        assert [text for text in swamp.told(_HARU) if "消えた" in text or "見えなくなった" in text] == [told]

    def test_light_changed_in_the_tick_before_going_is_the_light_it_was_seen_in(self, tmp_path: Path) -> None:
        """行為で明るくなった沼に 1 tick いてから獣が消えると、明るい所で見えていたので「大蛇の姿が見えなくなった。」と名前で届く。"""
        swamp = _Swamp(tmp_path, _lit(_IN_THE_BLACKOUT, "dark"))
        swamp.pass_time(1)
        swamp.act_on_light(Lighting.BRIGHT, ending_blackout=False)
        swamp.pass_time(1)
        swamp.act_on_light(Lighting.BRIGHT, ending_blackout=True)
        swamp.pass_time(1)

        assert "大蛇の姿が見えなくなった。" in swamp.told(_HARU)

    def test_light_a_happening_turned_on_is_the_light_it_is_seen_in_from_that_tick(self, tmp_path: Path) -> None:
        """tick 4 の出来事で明るくなった沼から tick 5 に獣が消えると、tick 4 の終わりの場面で見えていたので「大蛇の姿が見えなくなった。」と名前で届く。"""
        swamp = _Swamp(tmp_path, _LIGHTENS_WITH_A_LAMP.replace("tick_at_least: 5", "tick_at_least: 4"))
        swamp.pass_time(5)

        assert "大蛇の姿が見えなくなった。" in swamp.told(_HARU)

    def test_one_arriving_in_the_light_as_it_goes_is_named_though_it_came_from_the_dark(self, tmp_path: Path) -> None:
        """暗い沼から明るい岸辺へ着いた tick に消えた大蛇は、着いたときの明るさで、現れた文も消えた文も名前で届く。"""
        swamp = _Swamp(tmp_path, _lit(SWAMP_AT_NIGHT, "dark"))
        swamp.pass_time(3)
        swamp.walk(_HARU, _SWAMP, _SHORE)
        swamp.pass_time(2)

        assert [text for text in swamp.told(_MIO) if "大蛇" in text] == [
            "大蛇が「沼」の方から現れた。",
            "大蛇の姿が見えなくなった。",
        ]

    def test_kind_can_write_its_own_texts(self, tmp_path: Path) -> None:
        """大蛇の種類に emerged だけを書くと、湧いた文はその文に変わり、消えた文は共通の部品のままになる。"""
        swamp = _Swamp(
            tmp_path,
            SWAMP_AT_NIGHT.replace(
                "    gives_up_after: 4\n",
                "    gives_up_after: 4\n    perceptions:\n"
                '      emerged: { witness: { clear: "{monster}が水面を割って鎌首をもたげた。" }, sound: null }\n',
            ),
        )
        swamp.pass_time(5)

        told = swamp.told(_HARU)
        assert "大蛇が水面を割って鎌首をもたげた。" in told
        assert "大蛇の姿が見えなくなった。" in told

    def test_dead_body_is_gone_without_a_word(self, swamp: _Swamp) -> None:
        """夜に倒した大蛇の死骸が朝に消えても、沼のハルには姿が見えなくなった文が届かず、届くのは朝の知らせだけ。"""
        swamp.pass_time(2)
        swamp.strike(_FIRST, 20)
        swamp.pass_time(2)
        swamp.forget()
        swamp.pass_time(1)

        assert (swamp.in_world(), swamp.told(_HARU)) == ([], ["朝になった。"])
