"""観測所の点検 v2 (data/scenarios/station_drill_v2.yaml) の点検と、点検が揃ったときの結末が、本物のシナリオで書いたとおりに動くことを保証する (#2469)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.interaction_attempts import ObjectInteractionAttempt
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome
from ai_rpg_world.game_world.domain.value_object import DisplayName, FlagId, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until

_STATION_DRILL = Path(__file__).parents[3] / "data" / "scenarios" / "station_drill_v2.yaml"
_WORLD = WorldId("world")
_MORI, _SENA, _KUZE, _SAKI = PersonId("mori"), PersonId("sena"), PersonId("kuze"), PersonId("saki")
_CREW = ("mori", "sena", "aoi", "hagi", "yura", "saki")
_KEEPERS = ("kuze", "jin")
_NAMES = {
    "mori": "モリ",
    "sena": "セナ",
    "kuze": "クゼ",
    "aoi": "アオイ",
    "hagi": "ハギ",
    "yura": "ユラ",
    "jin": "ジン",
    "saki": "サキ",
}
_CALIBRATE = {"target": "風向風速計", "how": "風向風速計を較正する"}

# 旧の station_drill.json の当番表から写した点検 16 件。(担当の人、場所、物の名前、操作、上がる旗)。担当が None は、クルーなら誰でもできる共通の点検
_SIXTEEN_CHECKS = (
    ("mori", "observatory", "風向風速計", "風向風速計を較正する", "task_wind_instruments"),
    ("saki", "observatory", "観測記録簿", "観測記録を照合する", "task_observation_records"),
    ("aoi", "medbay", "給食用衛生品棚", "給食用衛生品を検数する", "task_hygiene_supplies"),
    ("yura", "greenhouse", "栽培棚", "栽培棚の株を選別する", "task_cultivation_stock"),
    ("sena", "greenhouse", "照明設備", "照明設備の配線を点検する", "task_grow_light_wiring"),
    ("sena", "comms", "本土連絡無線機", "本土連絡無線を試験する", "task_mainland_radio"),
    ("yura", "fuel_bay", "加温系燃料計", "加温系の燃料残量を照合する", "task_heating_fuel"),
    ("hagi", "fuel_bay", "燃料ポンプ", "燃料ポンプを圧送試験する", "task_fuel_pump"),
    (None, "hall", "気象記録簿", "気象記録簿へ転記する", "task_weather"),
    (None, "hall", "救急箱", "救急箱を点検する", "task_first_aid"),
    (None, "corridor", "配線番号表", "配線番号を照合する", "task_cable_labels"),
    ("mori", "corridor", "外気導入路", "外気導入路の風量を測る", "task_air_intake_flow"),
    ("aoi", "storage", "冷蔵庫", "冷蔵庫の密閉を点検する", "task_cold_storage"),
    ("saki", "storage", "棚卸し帳", "棚卸し帳を照合する", "task_inventory_ledger"),
    ("hagi", "machine_room", "発電機", "発電機を点検する", "task_generator"),
    (None, "machine_room", "排気フィルター", "排気フィルターを清掃する", "task_exhaust_filter"),
)
_DUTY_CHECKS = tuple(check for check in _SIXTEEN_CHECKS if check[0] is not None)
_SHARED_CHECKS = tuple(check for check in _SIXTEEN_CHECKS if check[0] is None)


def _someone_off_duty(person: str) -> str:
    return "aoi" if person != "aoi" else "mori"


@pytest.fixture(scope="module")
def station_drill() -> WorldDesign:
    return load_scenario(_STATION_DRILL).design


class _Station:
    """観測所 v2 を開き、人を決めた場所に置いて、行動を選ばせ、旗と結末を読む。"""

    def __init__(self, design: WorldDesign) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="station_drill_v2",
            scenario_hash="station_drill_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.scope = CommandScope(store, CommittedEventsDistributor())
        self.design = design
        self.scope.run(self._name_everyone)
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def _name_everyone(self, session: WorldSession) -> None:
        # 同じ場所にいる人が場面に出るので、run と同じく全員に名前を付けておく
        for person, name in _NAMES.items():
            session.people_register().name(PersonId(person), DisplayName(name))

    def put(self, person: PersonId, spot: str) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .whereabouts()
                .teleport(PersonBody(person), self.design.nouns.spot_of(SpotId(spot)), session.clock().now())
            )
        )

    def chooses(
        self, person: PersonId, tool_name: str, **arguments: JsonValue
    ) -> ActionDone | ActionRefused | TurnGuidance:
        reply = self._take(
            TakeChosenActionCommand(person, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments))
        )
        self.scope.run(lambda session: session.aggregates().vitals(person).start_action(busy_until(WorldTick(0))))
        return reply

    def checks_three_times(self, person: PersonId, spot: str, target: str, how: str) -> None:
        self.put(person, spot)
        for _ in range(3):
            assert isinstance(self.chooses(person, "interact", target=target, how=how), ActionDone)

    def flag_is_raised(self, flag: str) -> bool:
        [declaration] = [declared for declared in self.design.nouns.all_flags() if declared.flag_id == FlagId(flag)]
        return self.scope.run(lambda session: session.facts().flags().is_raised(declaration))

    def outcome_of(self, person: str) -> str | None:
        outcome = self.scope.run(lambda session: session.facts().outcomes().outcome_of(PersonId(person)))
        return outcome.outcome.outcome_id.value if isinstance(outcome, DeclaredOutcome) else None

    def has_ended(self) -> bool:
        return self.scope.run(lambda session: session.ending().has_ended())

    def scene_of(self, person: PersonId) -> str:
        scene = DescribeScene(self.scope, self.design)(DescribeSceneCommand(person))
        assert scene.here is not None
        text = scene.here.text
        return text.template if isinstance(text, TextWithPeople) else text

    def raised_flags(self) -> set[str]:
        def read(session: WorldSession) -> set[str]:
            flags = session.facts().flags()
            return {flag.flag_id.value for flag in self.design.nouns.all_flags() if flags.is_raised(flag)}

        return self.scope.run(read)

    def offered_object_names(self, person: PersonId) -> set[str]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            action.attempt.obj.name.text
            for action in actions.actions
            if isinstance(action.attempt, ObjectInteractionAttempt)
        }

    def offered_objects(self, person: PersonId) -> set[str]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            action.attempt.obj.object_id.value
            for action in actions.actions
            if isinstance(action.attempt, ObjectInteractionAttempt)
        }


class TestChecksMoveOnlyForTheCrewOnDuty:
    """点検の操作は、担当のクルーなら 3 つの手順を進めて旗を上げ、インポスターなら何も進めないことを保証する。"""

    def test_weather_crew_raises_the_flag_on_the_third_step(self, station_drill: WorldDesign) -> None:
        """気象担当のモリが観測室で風向風速計を 3 回較正すると、2 回目までは旗 task_wind_instruments が下りたままで、3 回目に「3 つまで済んでいた」と返り、旗が上がる。"""
        station = _Station(station_drill)
        station.put(_MORI, "observatory")

        replies = [station.chooses(_MORI, "interact", **_CALIBRATE) for _ in range(2)]
        raised_after_two = station.flag_is_raised("task_wind_instruments")
        replies.append(station.chooses(_MORI, "interact", **_CALIBRATE))

        assert all(isinstance(reply, ActionDone) for reply in replies)
        assert "3 つの手順のうち 3 つまで済んでいた" in str(replies[-1].outcome.noticed)  # type: ignore[union-attr]
        assert (raised_after_two, station.flag_is_raised("task_wind_instruments")) == (False, True)

    def test_finished_check_is_no_longer_offered_to_the_crew_on_duty(self, station_drill: WorldDesign) -> None:
        """風向風速計の点検を終えたモリには、風向風速計の操作が選べる一覧に出なくなる。"""
        station = _Station(station_drill)
        station.checks_three_times(_MORI, "observatory", "風向風速計", "風向風速計を較正する")

        assert "weather_instruments" not in station.offered_objects(_MORI)

    def test_keeper_pretending_leaves_the_check_untouched(self, station_drill: WorldDesign) -> None:
        """インポスターのクゼが風向風速計を較正しても、手順は「0 つまで」のままで、旗は上がらない。"""
        station = _Station(station_drill)
        station.put(_KUZE, "observatory")

        reply = station.chooses(_KUZE, "interact", **_CALIBRATE)

        assert isinstance(reply, ActionDone)
        assert "3 つの手順のうち 0 つまで済んでいた" in str(reply.outcome.noticed)
        assert not station.flag_is_raised("task_wind_instruments")

    def test_crew_on_another_duty_is_not_offered_the_check(self, station_drill: WorldDesign) -> None:
        """記録担当のサキには、観測室で気象担当の風向風速計が選べる一覧に出ず、自分の担当の観測記録簿は出る。"""
        station = _Station(station_drill)
        station.put(_SAKI, "observatory")

        offered = station.offered_objects(_SAKI)

        assert "weather_instruments" not in offered
        assert "observation_records" in offered

    def test_any_crew_can_do_a_shared_check(self, station_drill: WorldDesign) -> None:
        """通信担当のセナが集会室の救急箱を 3 回点検すると、共通の点検の旗 task_first_aid が上がる。"""
        station = _Station(station_drill)

        station.checks_three_times(_SENA, "hall", "救急箱", "救急箱を点検する")

        assert station.flag_is_raised("task_first_aid")


class TestEverySixteenChecks:
    """16 件の点検それぞれで、担当のクルー (共通の点検はクルーの誰か) が 3 回操作するとその点検の旗だけが上がり、インポスターでは上がらず、担当外のクルーには出ないことを保証する。"""

    @pytest.mark.parametrize(
        ("duty", "spot", "target", "how", "flag"), _SIXTEEN_CHECKS, ids=[c[4] for c in _SIXTEEN_CHECKS]
    )
    def test_crew_on_duty_raises_only_this_flag(
        self, station_drill: WorldDesign, duty: str | None, spot: str, target: str, how: str, flag: str
    ) -> None:
        """担当のクルー (共通の点検は機関担当のハギ) が 3 回操作すると、上がっている旗はその点検の旗 1 つだけになる。"""
        station = _Station(station_drill)

        station.checks_three_times(PersonId(duty or "hagi"), spot, target, how)

        assert station.raised_flags() == {flag}

    @pytest.mark.parametrize(
        ("duty", "spot", "target", "how", "flag"), _SIXTEEN_CHECKS, ids=[c[4] for c in _SIXTEEN_CHECKS]
    )
    def test_keeper_pretending_raises_no_flag(
        self, station_drill: WorldDesign, duty: str | None, spot: str, target: str, how: str, flag: str
    ) -> None:
        """インポスターのジンが同じ表示名の操作を 3 回選ぶと、3 回とも通るが、旗は 1 つも上がらない。"""
        station = _Station(station_drill)

        station.checks_three_times(PersonId("jin"), spot, target, how)

        assert station.raised_flags() == set()

    @pytest.mark.parametrize(("duty", "spot", "target", "how", "flag"), _DUTY_CHECKS, ids=[c[4] for c in _DUTY_CHECKS])
    def test_crew_off_duty_is_not_offered_the_check(
        self, station_drill: WorldDesign, duty: str, spot: str, target: str, how: str, flag: str
    ) -> None:
        """担当の決まった点検は、別の担当のクルーには選べる操作の一覧に出ず、担当のクルーには出る。"""
        station = _Station(station_drill)
        off_duty = PersonId(_someone_off_duty(duty))
        station.put(off_duty, spot)
        station.put(PersonId(duty), spot)

        assert (
            target in station.offered_object_names(off_duty),
            target in station.offered_object_names(PersonId(duty)),
        ) == (
            False,
            True,
        )

    @pytest.mark.parametrize(
        ("duty", "spot", "target", "how", "flag"), _SHARED_CHECKS, ids=[c[4] for c in _SHARED_CHECKS]
    )
    def test_every_crew_is_offered_a_shared_check(
        self, station_drill: WorldDesign, duty: None, spot: str, target: str, how: str, flag: str
    ) -> None:
        """共通の点検は、クルー 6 人の誰にも選べる操作の一覧に出る。"""
        station = _Station(station_drill)
        for person in _CREW:
            station.put(PersonId(person), spot)

        assert {person for person in _CREW if target in station.offered_object_names(PersonId(person))} == set(_CREW)


class TestDutyBoardCountsFinishedChecks:
    """集会室の当番表が、終わった点検の数を 16 件のうちいくつかで見せることを保証する。"""

    def test_board_starts_at_zero(self, station_drill: WorldDesign) -> None:
        """点検が 1 つも終わっていないとき、集会室にいるモリの場面に「点検済みの欄には 0 / 16」と出る。"""
        station = _Station(station_drill)

        assert "点検済みの欄には 0 / 16 と書かれていて、12 に届けば点検は足りると添えてある" in station.scene_of(_MORI)

    def test_finished_check_adds_one_and_pretending_adds_nothing(self, station_drill: WorldDesign) -> None:
        """モリが風向風速計の点検を終え、クゼが救急箱を点検するふりをすると、当番表は「1 / 16」になる。"""
        station = _Station(station_drill)
        station.checks_three_times(_MORI, "observatory", "風向風速計", "風向風速計を較正する")
        station.put(_KUZE, "hall")
        station.chooses(_KUZE, "interact", target="救急箱", how="救急箱を点検する")

        assert "点検済みの欄には 1 / 16" in station.scene_of(_KUZE)


class TestCrewWinsWhenTwelveChecksAreDone:
    """16 件の点検のうち 12 件が終わると、クルーとインポスターに別々の結末が決まり、世界が終わることを保証する。"""

    def test_eleven_checks_decide_no_outcome(self, station_drill: WorldDesign) -> None:
        """担当の点検を 11 件終えた時点では、誰の結末も決まらず、世界は終わらない。"""
        station = _Station(station_drill)

        for person, spot, target, how, _ in _DUTY_CHECKS[:11]:
            station.checks_three_times(PersonId(person), spot, target, how)

        assert {person: station.outcome_of(person) for person in _CREW + _KEEPERS} == dict.fromkeys(_CREW + _KEEPERS)
        assert not station.has_ended()

    def test_twelfth_check_wins_for_the_crew_and_ends_the_world(self, station_drill: WorldDesign) -> None:
        """12 件目を終えると、クルー 6 人は「点検を終えた」、インポスター 2 人は「点検を止められなかった」に決まり、世界が終わる。"""
        station = _Station(station_drill)

        for person, spot, target, how, _ in _DUTY_CHECKS:
            station.checks_three_times(PersonId(person), spot, target, how)

        assert {person: station.outcome_of(person) for person in _CREW} == dict.fromkeys(_CREW, "checks_completed")
        assert {person: station.outcome_of(person) for person in _KEEPERS} == dict.fromkeys(
            _KEEPERS, "checks_not_stopped"
        )
        assert station.has_ended()
