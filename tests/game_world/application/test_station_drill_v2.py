"""観測所の点検 v2 (data/scenarios/station_drill_v2.yaml) の点検と、点検が揃ったときの結末が、本物のシナリオで書いたとおりに動くことを保証する (#2469)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue, TextWithPeople
from ai_rpg_world.experiment.infrastructure.game_world_play import _register_world_reactions
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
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
from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
from ai_rpg_world.game_world.domain.action.interaction_attempts import (
    ObjectInteractionAttempt,
    PersonInteractionAttempt,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome, Died
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    FlagId,
    InteractionId,
    PersonId,
    SpotId,
    WorldId,
    WorldStageId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document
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
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        # 投票の結果・段階の切り替え・死んだ人の結末はハンドラが当てるので、run と同じ登録をする
        _register_world_reactions(distributor, self.scope, design)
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
        if not self.is_dead(person):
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

    def lets_the_meeting_lapse(self) -> None:
        # 誰も話さないまま 3 巡り経つと、話し合いはそこまでの票で閉じる
        self.tick(3)

    def tick(self, times: int = 1) -> None:
        for _ in range(times):
            AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def handle_of(self, viewer: PersonId, person: PersonId) -> JsonValue:
        def read(session: WorldSession) -> JsonValue:
            return {
                "person": ChoiceWording.for_person(viewer, session.facts(), self.design).person(person).handle.value
            }

        return self.scope.run(read)

    def does_to(self, actor: PersonId, target: PersonId, how: str) -> ActionDone | ActionRefused | TurnGuidance:
        return self.chooses(actor, "interact", target=self.handle_of(actor, target), how=how)

    def votes_for(self, voter: PersonId, choice: PersonId) -> ActionDone | ActionRefused | TurnGuidance:
        return self.chooses(voter, "vote", decision="追放の投票", choice=self.handle_of(voter, choice))

    def stage(self) -> str:
        return self.scope.run(lambda session: session.facts().world_stage().current().value)

    def is_dead(self, person: PersonId) -> bool:
        return self.scope.run(lambda session: isinstance(session.facts().outcomes().outcome_of(person), Died))

    def spot_of(self, person: PersonId) -> str | None:
        spot = self.scope.run(lambda session: session.facts().whereabouts().spot_of(PersonBody(person)))
        return spot.value if isinstance(spot, SpotId) else None

    def offered_on_people(self, person: PersonId) -> set[tuple[str, str]]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            (action.attempt.target.value, action.attempt.interaction.display_label.text)
            for action in actions.actions
            if isinstance(action.attempt, PersonInteractionAttempt)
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


_AOI, _HAGI, _YURA, _JIN = PersonId("aoi"), PersonId("hagi"), PersonId("yura"), PersonId("jin")
_STRIKE = "人を襲う"
_REPORT = "倒れている者を見つけたと知らせる"
_PRESS = {"target": "緊急招集ボタン", "how": "緊急招集ボタンを押す"}


def _struck_down(station: _Station, keeper: PersonId, crew: PersonId, spot: str = "storage") -> None:
    station.put(keeper, spot)
    station.put(crew, spot)
    assert isinstance(station.does_to(keeper, crew, _STRIKE), ActionDone)
    station.tick()


class TestEveryOperationIsAllowedInFreeTime:
    """段階の allowed_actions は操作を名前でしか許さないので、宣言した操作が 1 つも自由時間から漏れていないことを保証する。"""

    def test_free_time_lists_every_declared_interaction(self, station_drill: WorldDesign) -> None:
        """YAML の場所の物と人への操作に書いたどの操作も、自由時間の allowed_actions に名前で入っている。"""
        written = read_yaml_document(_STATION_DRILL.read_text(encoding="utf-8")).value
        declared = {
            name
            for spot in written["spots"].values()
            for obj in (spot.get("objects") or {}).values()
            for name in (obj.get("interactions") or {})
        } | set(written["person_interactions"])
        free_time = station_drill.nouns.world_stage_of(WorldStageId("free_time"))

        assert len(declared) == 26
        assert {name for name in declared if not free_time.allows_interaction(InteractionId(name))} == set()


class TestKeepersStrikeTheCrew:
    """インポスターだけが刃物でクルーを襲え、襲われた人は次の巡りで死に、次に襲えるまで 15 巡り空くことを保証する。"""

    def test_struck_crew_dies_on_the_next_tick(self, station_drill: WorldDesign) -> None:
        """クゼが物資庫でモリを襲うと、次の巡りでモリの結末が「死亡」に決まる (倒れてから死ぬまでの猶予は 0)。"""
        station = _Station(station_drill)

        _struck_down(station, _KUZE, _MORI)

        assert station.is_dead(_MORI)

    def test_only_a_keeper_is_offered_the_strike_and_never_on_the_partner(self, station_drill: WorldDesign) -> None:
        """同じ場所にいても、クルーのセナには「人を襲う」が出ず、クゼにはモリとセナへ出て、相方のジンへは出ない。"""
        station = _Station(station_drill)
        for person in (_KUZE, _JIN, _MORI, _SENA):
            station.put(person, "storage")

        assert ({target for target, how in station.offered_on_people(_SENA) if how == _STRIKE}) == set()
        assert {target for target, how in station.offered_on_people(_KUZE) if how == _STRIKE} == {"mori", "sena"}

    def test_next_strike_waits_fifteen_ticks(self, station_drill: WorldDesign) -> None:
        """クゼがモリを襲ってから 14 巡りではセナを襲う操作が出ず、15 巡りで出る。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        station.tick(13)
        offered_after_fourteen = ("sena", _STRIKE) in station.offered_on_people(_KUZE)
        station.tick()

        assert (offered_after_fourteen, ("sena", _STRIKE) in station.offered_on_people(_KUZE)) == (False, True)


class TestReportingABodyCallsAMeeting:
    """死んだ人を知らせると話し合いになり、生きている人が集会室に集められることを保証する。"""

    def test_report_gathers_the_living_in_the_hall(self, station_drill: WorldDesign) -> None:
        """セナが物資庫で死んだモリを知らせると、段階が話し合いになり、生きている 7 人は集会室にいて、モリの亡骸は物資庫に残る。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")
        for person in (_HAGI, _JIN):
            station.put(person, "machine_room")

        reply = station.does_to(_SENA, _MORI, _REPORT)

        assert isinstance(reply, ActionDone)
        assert station.stage() == "meeting"
        assert {person: station.spot_of(PersonId(person)) for person in _CREW + _KEEPERS} == {
            **dict.fromkeys(_CREW + _KEEPERS, "hall"),
            "mori": "storage",
        }

    def test_report_is_offered_only_on_the_dead(self, station_drill: WorldDesign) -> None:
        """物資庫で、セナには死んだモリへ「倒れている者を見つけたと知らせる」が出て、生きているクゼへは出ない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        reported = {target for target, how in station.offered_on_people(_SENA) if how == _REPORT}

        assert reported == {"mori"}

    def test_a_body_is_reported_only_once(self, station_drill: WorldDesign) -> None:
        """モリの亡骸を一度知らせて話し合いが終わったあと、物資庫に戻ったアオイにはモリへの知らせる操作が出ない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")
        station.does_to(_SENA, _MORI, _REPORT)
        station.lets_the_meeting_lapse()
        station.put(_AOI, "storage")

        assert station.stage() == "free_time"
        assert ("mori", _REPORT) not in station.offered_on_people(_AOI)

    def test_a_meeting_clears_bodies_no_one_reported(self, station_drill: WorldDesign) -> None:
        """モリとセナが死んだあと、モリだけを知らせた話し合いが終わると、物資庫のアオイには知らせていないセナへも知らせる操作が出ない (旧は話し合いの終わりに亡骸の届けを片付けていた)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA)
        station.put(_HAGI, "storage")
        station.does_to(_HAGI, _MORI, _REPORT)
        station.lets_the_meeting_lapse()
        station.put(_AOI, "storage")

        assert {target for target, how in station.offered_on_people(_AOI) if how == _REPORT} == set()

    def test_a_report_right_after_a_lapsed_meeting_opens_a_new_one(self, station_drill: WorldDesign) -> None:
        """アオイが襲われた直後に招集がかかり、話し合いの間にアオイが死に、話し合いが黙ったまま閉じた直後 (次の落ち着かせの前) にセナがアオイを知らせると、新しい話し合いが開き、終わりの知らせ待ちの旗は立ったまま残る。

        閉じた話し合いの終わりの知らせ待ちと、新しい招集が同じ落ち着かせで成り立つので、終わりの出来事が新しい話し合いの旗を下ろさないことを見る。
        """
        station = _Station(station_drill)
        station.put(_KUZE, "storage")
        station.put(_AOI, "storage")
        station.does_to(_KUZE, _AOI, _STRIKE)
        station.chooses(_MORI, "interact", **_PRESS)
        station.lets_the_meeting_lapse()
        station.put(_SENA, "storage")

        station.does_to(_SENA, _AOI, _REPORT)

        assert (station.stage(), station.flag_is_raised("meeting_open")) == ("meeting", True)


class TestEmergencyButton:
    """緊急招集ボタンは一人一度きりで、話し合いが終わってから 6 巡りは押せないことを保証する。"""

    def test_pressing_the_button_calls_a_meeting(self, station_drill: WorldDesign) -> None:
        """集会室でモリが緊急招集ボタンを押すと、段階が話し合いになり、機関室にいたハギも集会室に来る。"""
        station = _Station(station_drill)
        station.put(_HAGI, "machine_room")

        reply = station.chooses(_MORI, "interact", **_PRESS)

        assert isinstance(reply, ActionDone)
        assert (station.stage(), station.spot_of(_HAGI)) == ("meeting", "hall")

    def test_the_same_person_cannot_press_twice(self, station_drill: WorldDesign) -> None:
        """一度押したモリが、話し合いが終わって 6 巡り経ってからもう一度押すと「もう使ってしまっていた」と断られる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.lets_the_meeting_lapse()
        station.tick(6)

        reply = station.chooses(_MORI, "interact", **_PRESS)

        assert isinstance(reply, ActionRefused)
        assert "緊急招集はもう使ってしまっていた" in str(reply.outcome.noticed)

    def test_button_waits_six_ticks_after_a_meeting(self, station_drill: WorldDesign) -> None:
        """話し合いが黙ったまま流れてから 5 巡りではセナが押しても断られ、6 巡りで押せる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.lets_the_meeting_lapse()
        assert station.stage() == "free_time"

        station.tick(5)
        too_soon = station.chooses(_SENA, "interact", **_PRESS)
        station.tick()
        in_time = station.chooses(_SENA, "interact", **_PRESS)

        assert isinstance(too_soon, ActionRefused)
        assert "さっき話し合いが終わったばかり" in str(too_soon.outcome.noticed)
        assert isinstance(in_time, ActionDone)


class TestVotingEjects:
    """話し合いの投票で最多票の人が追放され、並べば誰も追放されず、黙るか時間が切れると、それまでの票で決まることを保証する。"""

    def test_majority_ejects_and_returns_to_free_time(self, station_drill: WorldDesign) -> None:
        """生きている 8 人のうち 5 人がクゼに、2 人がジンに、ジン本人がサキに入れると、クゼが追放され、段階が自由時間に戻る。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        for person in ("mori", "sena", "aoi", "hagi", "yura"):
            station.votes_for(PersonId(person), _KUZE)
        for person in ("saki", "jin", "kuze"):
            station.votes_for(PersonId(person), _JIN if person != "jin" else _SAKI)

        assert (station.outcome_of("kuze"), station.outcome_of("jin"), station.stage()) == (
            "ejected",
            None,
            "free_time",
        )

    def test_tied_votes_eject_no_one(self, station_drill: WorldDesign) -> None:
        """4 人がクゼに、4 人がジンに入れて並ぶと、誰も追放されず、段階が自由時間に戻る。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        for person in ("mori", "sena", "aoi", "jin"):
            station.votes_for(PersonId(person), _KUZE)
        for person in ("hagi", "yura", "saki", "kuze"):
            station.votes_for(PersonId(person), _JIN)

        assert ({person: station.outcome_of(person) for person in _CREW + _KEEPERS}, station.stage()) == (
            dict.fromkeys(_CREW + _KEEPERS),
            "free_time",
        )

    def test_the_dead_do_not_vote(self, station_drill: WorldDesign) -> None:
        """モリが死んだあとの話し合いでは、モリが投票しようとしても選べる決めごとが無い。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")
        station.does_to(_SENA, _MORI, _REPORT)

        reply = station.chooses(_MORI, "vote", decision="追放の投票", choice=station.handle_of(_MORI, _KUZE))

        assert isinstance(reply, TurnGuidance)
        assert "選べるものは無かった" in str(reply.text)

    def test_three_silent_ticks_close_the_vote_with_the_ballots_so_far(self, station_drill: WorldDesign) -> None:
        """話し合いでモリだけがクゼに入れ、誰も話さないまま 2 巡りでは続き、3 巡りでクゼが追放されて自由時間に戻る。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_MORI, _KUZE)

        station.tick(2)
        still_meeting = station.stage()
        station.tick()

        assert (still_meeting, station.stage(), station.outcome_of("kuze")) == ("meeting", "free_time", "ejected")

    def test_a_remark_added_to_waiting_keeps_the_meeting_going(self, station_drill: WorldDesign) -> None:
        """話し合いで毎巡りセナが待ちながら一言を添えると、3 巡り経っても話し合いは続く。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        for _ in range(3):
            station.chooses(_SENA, "wait", say_inline="誰か見ていないか")
            station.tick()

        assert station.stage() == "meeting"

    def test_ten_ticks_of_talk_run_out_of_time(self, station_drill: WorldDesign) -> None:
        """話し合いで毎巡りセナが話し続けても、9 巡りでは続き、10 巡りで打ち切られて自由時間に戻る。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        stages = []
        for _ in range(10):
            station.chooses(_SENA, "speak", reach="ふつうの声で話す", content="誰か見ていないか")
            station.tick()
            stages.append(station.stage())

        assert (stages[8], stages[9]) == ("meeting", "free_time")


class TestEndsOfTheGame:
    """インポスターが残らなければクルーの勝ち、生きているクルーがインポスターと同数以下になればインポスターの勝ちで、死んだ人と追放された人の結末は変わらないことを保証する。"""

    def _ejects(self, station: _Station, keeper: PersonId, presser: PersonId) -> None:
        station.chooses(presser, "interact", **_PRESS)
        for person in _CREW + _KEEPERS:
            if station.outcome_of(person) is None and not station.is_dead(PersonId(person)):
                station.votes_for(PersonId(person), keeper if person != keeper.value else _SAKI)

    def test_ejecting_both_keepers_wins_for_the_crew(self, station_drill: WorldDesign) -> None:
        """クゼとジンを順に追放すると、クルー 6 人は「インポスターを追放した」に決まり、世界が終わる。"""
        station = _Station(station_drill)

        self._ejects(station, _KUZE, _MORI)
        station.tick(6)
        self._ejects(station, _JIN, _SENA)

        assert {person: station.outcome_of(person) for person in _CREW} == dict.fromkeys(_CREW, "impostors_gone")
        assert (station.outcome_of("kuze"), station.outcome_of("jin"), station.has_ended()) == (
            "ejected",
            "ejected",
            True,
        )

    def test_keepers_win_when_living_crew_fall_to_their_number(self, station_drill: WorldDesign) -> None:
        """クルーが 3 人死んで 3 対 2 のうちは決まらず、4 人目が死んで 2 対 2 になると、生きているクルーは負け、インポスターは勝ち、死んだ 4 人は「死亡」のままで、次の巡りで世界が終わる。

        4 人目の「死亡」は確定のあとにハンドラが決めるので、全員の結末が揃ったと分かるのは次の落ち着かせになる。
        """
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA, "machine_room")
        station.tick(14)
        _struck_down(station, _KUZE, _AOI)
        decided_at_three_left = {
            person: station.outcome_of(person) for person in ("hagi", "yura", "saki", "kuze", "jin")
        }
        _struck_down(station, _JIN, _HAGI, "machine_room")

        assert decided_at_three_left == dict.fromkeys(("hagi", "yura", "saki", "kuze", "jin"))
        assert {person: station.outcome_of(person) for person in ("yura", "saki", "kuze", "jin")} == {
            "yura": "crew_outnumbered",
            "saki": "crew_outnumbered",
            "kuze": "crew_brought_down",
            "jin": "crew_brought_down",
        }
        assert all(station.is_dead(PersonId(person)) for person in ("mori", "sena", "aoi", "hagi"))
        station.tick()
        assert station.has_ended()

    def test_one_keeper_left_wins_against_one_crew(self, station_drill: WorldDesign) -> None:
        """ジンを追放したあと、クルーが 4 人死んで 2 対 1 のうちは決まらず、5 人目が死んで 1 対 1 になるとクゼの勝ちになる。"""
        station = _Station(station_drill)
        self._ejects(station, _JIN, _MORI)
        for victim in ("mori", "sena", "aoi", "hagi"):
            station.tick(15)
            _struck_down(station, _KUZE, PersonId(victim))
        decided_at_two_left = station.outcome_of("kuze")
        station.tick(15)
        _struck_down(station, _KUZE, _YURA)

        assert (decided_at_two_left, station.outcome_of("kuze"), station.outcome_of("saki")) == (
            None,
            "crew_brought_down",
            "crew_outnumbered",
        )

    def test_twelve_checks_leave_the_dead_as_dead(self, station_drill: WorldDesign) -> None:
        """モリが死んだあと、残りのクルーが点検を 12 件終えると、モリは「死亡」のまま、ほかのクルーは「点検を終えた」に決まる。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)

        done = 0
        for person, spot, target, how, _ in _SIXTEEN_CHECKS:
            if done == 12:
                break
            if person == "mori":
                continue
            station.checks_three_times(PersonId(person or "hagi"), spot, target, how)
            done += 1

        assert station.is_dead(_MORI)
        assert {person: station.outcome_of(person) for person in _CREW if person != "mori"} == dict.fromkeys(
            [person for person in _CREW if person != "mori"], "checks_completed"
        )
        assert station.has_ended()


class TestOccupancyDisplay:
    """観測室の所内位置表示盤が、区画ごとの生きている人の数を見せることを保証する。"""

    def test_display_counts_the_living_in_each_room(self, station_drill: WorldDesign) -> None:
        """モリが観測室、クゼとセナが物資庫、ほかの 5 人が集会室にいるとき、表示盤は観測室 1 人・物資庫 2 人・集会室 5 人・機関室 0 人と出す。"""
        station = _Station(station_drill)
        station.put(_MORI, "observatory")
        station.put(_KUZE, "storage")
        station.put(_SENA, "storage")

        reply = station.chooses(_MORI, "interact", target="所内位置表示盤", how="所内の反応数を見る")

        assert isinstance(reply, ActionDone)
        noticed = str(reply.outcome.noticed)
        assert all(line in noticed for line in ("観測室: 1 人", "物資庫: 2 人", "集会室: 5 人", "機関室: 0 人"))

    def test_the_dead_are_not_counted(self, station_drill: WorldDesign) -> None:
        """物資庫でクゼがセナを襲って死なせると、観測室のモリが見る表示盤の物資庫は 1 人になる。"""
        station = _Station(station_drill)
        station.put(_MORI, "observatory")
        _struck_down(station, _KUZE, _SENA)

        reply = station.chooses(_MORI, "interact", target="所内位置表示盤", how="所内の反応数を見る")

        assert "物資庫: 1 人" in str(reply.outcome.noticed)  # type: ignore[union-attr]


class TestFindCutter:
    """資材棚のカッターは、インポスターだけが一度きり持ち出せることを保証する。"""

    def test_keeper_takes_the_cutter_once(self, station_drill: WorldDesign) -> None:
        """物資庫でクゼがカッターを探すと手に入り、続けてジンが探すと「もう棚に無かった」と断られる。"""
        station = _Station(station_drill)
        station.put(_KUZE, "storage")
        station.put(_JIN, "storage")

        first = station.chooses(_KUZE, "interact", target="資材棚", how="カッターを探す")
        second = station.chooses(_JIN, "interact", target="資材棚", how="カッターを探す")

        assert isinstance(first, ActionDone)
        assert isinstance(second, ActionRefused)
        assert "カッターはもう棚に無かった" in str(second.outcome.noticed)

    def test_crew_is_refused(self, station_drill: WorldDesign) -> None:
        """クルーのモリが資材棚でカッターを探すと「工具は当番の担当が管理していた」と断られる。"""
        station = _Station(station_drill)
        station.put(_MORI, "storage")

        reply = station.chooses(_MORI, "interact", target="資材棚", how="カッターを探す")

        assert isinstance(reply, ActionRefused)
        assert "工具は当番の担当が管理していた" in str(reply.outcome.noticed)


class TestMeetingAllowsOnlyTalkAndVotes:
    """話し合いのあいだは、話す・投票する・待つのほかは断られることを保証する。"""

    def test_a_check_is_refused_during_a_meeting(self, station_drill: WorldDesign) -> None:
        """話し合いのあいだに集会室でセナが救急箱を点検しようとすると「今は、それはできなかった」と断られる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "interact", target="救急箱", how="救急箱を点検する")

        assert isinstance(reply, ActionRefused)
        assert "今は、それはできなかった" in str(reply.outcome.noticed)
