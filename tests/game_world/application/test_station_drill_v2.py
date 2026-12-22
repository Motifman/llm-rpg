"""観測所の点検 v2 (data/scenarios/station_drill_v2.yaml) の点検と、点検が揃ったときの結末が、本物のシナリオで書いたとおりに動くことを保証する (#2469)。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ai_rpg_world.being.application.action_tools import ActionTools
from ai_rpg_world.being.application.names_for_people import name_for, text_naming_people
from ai_rpg_world.being.contract import (
    AgentMove,
    JsonValue,
    Observation,
    OfferedBeingTools,
    TextWithPeople,
)
from ai_rpg_world.experiment.infrastructure.game_world_play import (
    _register_perception_handlers,
    _register_world_reactions,
)
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.describe_action_taken import (
    DescribeActionTaken,
    DescribeActionTakenCommand,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices, OfferActionChoicesCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.available_actions import NotYet
from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
from ai_rpg_world.game_world.domain.action.interaction_attempts import (
    ObjectInteractionAttempt,
    PersonInteractionAttempt,
)
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome, Died
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    FlagId,
    InteractionId,
    PassageId,
    PersonId,
    SpotId,
    WorldId,
    WorldStageId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson, PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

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


def _as_read(body: TextWithPeople | str) -> str:
    if isinstance(body, str):
        return body
    return text_naming_people(body)


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)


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
        self._distributor = distributor
        self.scope = CommandScope(store, distributor)
        # 投票の結果・段階の切り替え・死んだ人の結末はハンドラが当てるので、run と同じ登録をする
        _register_world_reactions(distributor, self.scope, design)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        self._exit = exit
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        self.design = design
        self.scope.run(self._name_everyone)
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def shows_surroundings_on_arrival(self) -> None:
        _register_perception_handlers(
            self._distributor,
            self.scope,
            self.design,
            DeliverPerception(self.scope, self._exit, PerceptionReportsReceived()),
            self._exit,
        )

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

    def surroundings_read_by(self, person: PersonId) -> str:
        scene = DescribeScene(self.scope, self.design)(DescribeSceneCommand(person))
        assert scene.here is not None
        return _as_read(scene.here.text)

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

    def heard(self, person: PersonId) -> list[str]:
        return [
            body.template if isinstance(body := observation.body, TextWithPeople) else body
            for observation in self.observations.by_person.get(person, [])
        ]

    def read_by(self, person: PersonId) -> list[str]:
        return [_as_read(observation.body) for observation in self.observations.by_person.get(person, [])]

    def lighting_of(self, spot: str) -> Lighting:
        return self.scope.run(
            lambda session: (
                session.facts().atmospheres().atmosphere_of(self.design.nouns.spot_of(SpotId(spot))).lighting
            )
        )

    def is_passable(self, passage: str) -> bool:
        declared = self.design.nouns.passage_of(PassageId(passage))
        return self.scope.run(lambda session: session.facts().passages().is_traversable(declared))

    def offered_labels(self, person: PersonId) -> set[str]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            interaction.display_label.text
            for action in actions.actions
            if (interaction := getattr(action.attempt, "interaction", None)) is not None
        }

    def waiting_labels(self, person: PersonId) -> set[str]:
        """「(まだできない)」と付く操作の名前。"""
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            interaction.display_label.text
            for action in actions.actions
            if isinstance(action.standing, NotYet)
            and (interaction := getattr(action.attempt, "interaction", None)) is not None
        }

    def uses_terminal(self, person: PersonId, how: str) -> ActionDone | ActionRefused | TurnGuidance:
        return self.chooses(person, "interact", target="制御端末", how=how)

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

    def departed_spot_of(self, person: PersonId) -> str | None:
        spot = self.scope.run(lambda session: session.facts().whereabouts().spot_of(DepartedPerson(person)))
        return spot.value if isinstance(spot, SpotId) else None

    def offered_on_people(self, person: PersonId) -> set[tuple[str, str]]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            (action.attempt.target.value, action.attempt.interaction.display_label.text)
            for action in actions.actions
            if isinstance(action.attempt, PersonInteractionAttempt)
        }

    def listed_choices(self, person: PersonId) -> str:
        choices = OfferActionChoices(self.scope, self.design)(OfferActionChoicesCommand(person))
        table = ActionTools(choices, OfferedBeingTools(), lambda person: "誰か", recall_limit=3).candidate_table()
        assert table is not None
        return str(table.text)

    def tool_definitions(self, person: PersonId) -> tuple[dict[str, object], ...]:
        choices = OfferActionChoices(self.scope, self.design)(OfferActionChoicesCommand(person))
        return ActionTools(choices, OfferedBeingTools(), lambda person: "誰か", recall_limit=3).definitions()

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


def _station_where_the_struck_fall(tmp_path: Path, grace: int) -> _Station:
    # 観測所 v2 は刺すとその場で死ぬので、倒れてから死ぬまでの間に起きることは、刺すと倒れて猶予を使い切って死ぬように書き換えて見る (#2556)
    shutil.copytree(_STATION_DRILL.parent / "common", tmp_path / "common")
    original = _STATION_DRILL.read_text(encoding="utf-8")
    written = original.replace("rules:\n", f"rules:\n  death: {{ grace: {grace} }}\n", 1).replace(
        "effect: { kill: { who: target } }", "effect: { damage: { who: target, amount: 100 } }"
    )
    assert written.count("death: {") == 1 and "kill:" not in written
    (tmp_path / "station.yaml").write_text(written, encoding="utf-8")
    return _Station(load_scenario(tmp_path / "station.yaml").design)


def _struck_down(station: _Station, keeper: PersonId, crew: PersonId, spot: str = "storage") -> None:
    station.put(keeper, spot)
    station.put(crew, spot)
    assert isinstance(station.does_to(keeper, crew, _STRIKE), ActionDone)
    station.tick()


class TestEveryOperationIsAllowedInFreeTime:
    """自由時間は作者の操作を種類で許すので、宣言したどの操作も自由時間に許され、話し合いでは断られることを保証する。"""

    def _declared(self) -> dict[str, ActionKind]:
        written = read_yaml_document(_STATION_DRILL.read_text(encoding="utf-8")).value
        on_objects = {
            name: ActionKind.INTERACT_WITH_OBJECT
            for spot in written["spots"].values()
            for obj in (spot.get("objects") or {}).values()
            for name in (obj.get("interactions") or {})
        }
        on_items = {
            name: ActionKind.INTERACT_WITH_CARRIED_ITEM
            for item in written["item_specs"].values()
            for name in (item.get("interactions") or {})
        }
        on_people = dict.fromkeys(written["person_interactions"], ActionKind.INTERACT_WITH_PERSON)
        return on_objects | on_items | on_people

    def test_free_time_allows_every_declared_interaction(self, station_drill: WorldDesign) -> None:
        """YAML の物・持ち物・人への操作に書いたどの操作 (34 個) も、名前を並べなくても、自由時間の段階は断らない。"""
        declared = self._declared()
        free_time = station_drill.nouns.world_stage_of(WorldStageId("free_time"))

        assert len(declared) == 34
        assert {
            name
            for name, kind in declared.items()
            if free_time.refusal_of_interaction(kind, InteractionId(name)) is not None
        } == set()

    def test_meeting_refuses_every_declared_interaction(self, station_drill: WorldDesign) -> None:
        """話し合いの段階は、YAML に書いたどの操作 (34 個) も断る。"""
        declared = self._declared()
        meeting = station_drill.nouns.world_stage_of(WorldStageId("meeting"))

        assert {
            name
            for name, kind in declared.items()
            if meeting.refusal_of_interaction(kind, InteractionId(name)) is not None
        } == set(declared)


class TestKeepersStrikeTheCrew:
    """インポスターだけが刃物でクルーを襲え、襲われた人はその場で死に、次に襲えるまで 15 巡り空くことを保証する。"""

    def test_struck_crew_dies_on_the_spot(self, station_drill: WorldDesign) -> None:
        """クゼが物資庫でモリを襲うと、時間が進む前に、モリの結末が「死亡」に決まり、去ったモリが物資庫に置かれる (倒れている時間が無い、#2556)。"""
        station = _Station(station_drill)
        station.put(_KUZE, "storage")
        station.put(_MORI, "storage")

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)

        assert (station.is_dead(_MORI), station.departed_spot_of(_MORI)) == (True, "storage")

    def test_struck_crew_dies_while_someone_else_moves_in_the_same_tick(self, station_drill: WorldDesign) -> None:
        """クゼが燃料庫でハギを襲った巡りに、サキが通信室から観測室へ歩いていても、その時間の経過は落ちず、ハギは死んで去ったハギが燃料庫に置かれたまま、サキは観測室に着く (#2531)。"""
        station = _Station(station_drill)
        station.put(_SAKI, "comms")
        station.put(_KUZE, "fuel_bay")
        station.put(_HAGI, "fuel_bay")
        assert isinstance(station.does_to(_KUZE, _HAGI, _STRIKE), ActionDone)
        station.chooses(_SAKI, "travel_to", destination="観測室")

        station.tick()

        assert (station.is_dead(_HAGI), station.departed_spot_of(_HAGI), station.spot_of(_SAKI)) == (
            True,
            "fuel_bay",
            "observatory",
        )

    def test_crew_beside_sees_the_strike_and_the_death_in_one_line(self, station_drill: WorldDesign) -> None:
        """物資庫でクゼがモリを襲うと、そばのセナには「クゼがモリに刃物を突き立てた。」と「モリが倒れ、そのまま息絶えた。」だけが届き、次の巡りに死んだことを言う文は届かない (#2556)。"""
        station = _Station(station_drill)
        for person in (_KUZE, _MORI, _SENA):
            station.put(person, "storage")
        station.observations.by_person.clear()

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)
        station.tick()

        assert station.read_by(_SENA) == ["クゼがモリに刃物を突き立てた。", "モリが倒れ、そのまま息絶えた。"]

    def test_the_keeper_sees_the_one_struck_die(self, station_drill: WorldDesign) -> None:
        """モリを襲ったクゼ本人には「モリが倒れ、そのまま息絶えた。」だけが届く (#2556)。"""
        station = _Station(station_drill)
        for person in (_KUZE, _MORI):
            station.put(person, "storage")
        station.observations.by_person.clear()

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)
        station.tick()

        assert station.read_by(_KUZE) == ["モリが倒れ、そのまま息絶えた。"]

    def test_the_one_struck_feels_the_blow_and_their_own_death(self, station_drill: WorldDesign) -> None:
        """刺されたモリ本人には「強い衝撃を受けた。誰にやられたのか分からない。」「あなたはその場で息絶えた。」がこの順に届く。死ぬと去った人としてはっきり見るが、殺したクゼの目撃の文 (「クゼがモリに刃物を突き立てた。」) も、外から見た死の文 (「モリが倒れ、そのまま息絶えた。」) も届かない (#2556、#2699)。"""
        station = _Station(station_drill)
        for person in (_KUZE, _MORI, _SENA):
            station.put(person, "storage")
        station.observations.by_person.clear()

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)
        station.tick()

        assert station.read_by(_MORI) == [
            "強い衝撃を受けた。誰にやられたのか分からない。",
            "あなたはその場で息絶えた。",
        ]

    def test_the_body_can_be_reported_in_the_round_of_the_strike(self, station_drill: WorldDesign) -> None:
        """物資庫でクゼがモリを襲った直後、時間が進む前に、そばのセナにはモリへ「倒れている者を見つけたと知らせる」が出る (#2556)。"""
        station = _Station(station_drill)
        for person in (_KUZE, _MORI, _SENA):
            station.put(person, "storage")

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)

        assert ("mori", _REPORT) in station.offered_on_people(_SENA)

    def test_someone_coming_in_the_round_of_the_strike_finds_the_body_not_breathing(
        self, station_drill: WorldDesign
    ) -> None:
        """物資庫でクゼがモリを襲った同じ巡りに、ジンが観測室から通気口で物資庫へ出ると、着いた場面は「ここにはセナ、クゼがいる。モリが倒れたまま、息をしていない。」になる (#2556)。"""
        station = _Station(station_drill)
        station.shows_surroundings_on_arrival()
        for person in (_KUZE, _MORI, _SENA):
            station.put(person, "storage")
        station.put(_JIN, "observatory")
        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)
        station.observations.by_person.clear()

        assert isinstance(station.chooses(_JIN, "interact", **_INTO_THE_VENT), ActionDone)

        assert "ここにはセナ、クゼがいる。モリが倒れたまま、息をしていない。" in station.read_by(_JIN)

    def test_only_a_keeper_is_offered_the_strike_and_never_on_the_partner(self, station_drill: WorldDesign) -> None:
        """同じ場所にいても、クルーのセナには「人を襲う」が出ず、クゼにはモリとセナへ出て、相方のジンへは出ない。"""
        station = _Station(station_drill)
        for person in (_KUZE, _JIN, _MORI, _SENA):
            station.put(person, "storage")

        assert ({target for target, how in station.offered_on_people(_SENA) if how == _STRIKE}) == set()
        assert {target for target, how in station.offered_on_people(_KUZE) if how == _STRIKE} == {"mori", "sena"}

    def test_the_dark_hides_everyone_from_the_keeper_until_a_lantern_is_held(self, station_drill: WorldDesign) -> None:
        """停電中の物資庫で、クゼの一覧に「人を襲う」は出ない。ランタンを手に持つとモリに出て、襲うと、そばのセナに「クゼがモリに刃物を突き立てた。」と名前つきで届く。襲う役への説明「灯りのある場所でだけ人を襲える…」のとおり (#2689)。"""
        station = _Station(station_drill)
        for person in (_KUZE, _MORI, _SENA):
            station.put(person, "storage")
        station.uses_terminal(_KUZE, _CUT_POWER)
        offered_in_the_dark = {target for target, how in station.offered_on_people(_KUZE) if how == _STRIKE}
        station.chooses(_KUZE, "interact", target="非常用ランタンケース", how="ランタンを取り出す")
        station.chooses(_KUZE, "hold_item", item="手提げランタン")
        offered_by_lantern_light = {target for target, how in station.offered_on_people(_KUZE) if how == _STRIKE}

        assert isinstance(station.does_to(_KUZE, _MORI, _STRIKE), ActionDone)

        assert (offered_in_the_dark, offered_by_lantern_light) == (set(), {"mori", "sena"})
        assert any("クゼがモリに刃物を突き立てた。" in text for text in station.read_by(_SENA))

    def test_next_strike_waits_fifteen_ticks(self, station_drill: WorldDesign) -> None:
        """クゼがモリを襲ってから 14 巡りまでは、セナを襲う操作に「(まだできない)」と付き、15 巡りで印が取れる (#2702)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        station.tick(13)
        waiting_after_fourteen = station.waiting_labels(_KUZE)
        listed_after_fourteen = ("sena", _STRIKE) in station.offered_on_people(_KUZE)
        station.tick()

        assert (listed_after_fourteen, waiting_after_fourteen) == (True, {_STRIKE})
        assert (("sena", _STRIKE) in station.offered_on_people(_KUZE), station.waiting_labels(_KUZE)) == (True, set())

    def test_waiting_strike_is_marked_only_for_the_one_who_struck(self, station_drill: WorldDesign) -> None:
        """クゼが襲った直後の物資庫で、クゼの一覧ではセナへの「人を襲う」に「(まだできない)」と付き、相方のジンと死んだモリには出ない。ジンの一覧では印なしで並ぶ。クルーのセナの一覧には、操作の名前も印も出ない (#2702)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        for person in (_SENA, _JIN):
            station.put(person, "storage")

        strikes = {person for person, how in station.offered_on_people(_KUZE) if how == _STRIKE}
        listed = {person: station.listed_choices(person) for person in (_KUZE, _JIN, _SENA)}

        assert strikes == {"sena"}
        assert f'"{_STRIKE}" (まだできない)' in listed[_KUZE]
        assert f'"{_STRIKE}"' in listed[_JIN] and "まだできない" not in listed[_JIN]
        assert _STRIKE not in listed[_SENA] and "まだできない" not in listed[_SENA]


class TestReportingABodyCallsAMeeting:
    """死んだ人を知らせると話し合いになり、生きている人が集会室に集められることを保証する。"""

    def test_report_gathers_the_living_in_the_hall(self, station_drill: WorldDesign) -> None:
        """セナが物資庫で死んだモリを知らせると、段階が話し合いになり、生きている 7 人は集会室にいて、モリの亡骸は運び出されてどこにも無い (#2569)。"""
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
            "mori": None,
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
        """モリとセナが死んだあと、モリだけを知らせた話し合いが終わると、物資庫のアオイには知らせていないセナへも知らせる操作が出ない。招集のときに死んでいた人は、知らせていなくても亡骸が運び出される (#2569)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA)
        station.put(_HAGI, "storage")
        station.does_to(_HAGI, _MORI, _REPORT)
        station.lets_the_meeting_lapse()
        station.put(_AOI, "storage")

        assert {target for target, how in station.offered_on_people(_AOI) if how == _REPORT} == set()
        assert station.spot_of(_SENA) is None

    def test_a_report_right_after_a_lapsed_meeting_opens_a_new_one(self, tmp_path: Path) -> None:
        """刺すと倒れて猶予 0 で死ぬ観測所で、アオイが襲われた直後に招集がかかり、話し合いの間にアオイが死に、話し合いが黙ったまま閉じた直後 (次の落ち着かせの前) にセナがアオイを知らせると、新しい話し合いが開き、終わりの知らせ待ちの旗は立ったまま残る。

        閉じた話し合いの終わりの知らせ待ちと、新しい招集が同じ落ち着かせで成り立つので、終わりの出来事が新しい話し合いの旗を下ろさないことを見る。
        観測所 v2 は刺すとその場で死に、招集のときに亡骸は知らせ済みになるので、この並びは書き換えた観測所でだけ起きる (#2556)。
        """
        station = _station_where_the_struck_fall(tmp_path, 0)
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
        """話し合いが黙ったまま流れてから 5 巡りでは、セナの一覧のボタンに「(まだできない)」と付いて、押しても断られ、6 巡りで印が取れて押せる (#2702)。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.lets_the_meeting_lapse()
        assert station.stage() == "free_time"

        station.tick(5)
        assert '"緊急招集ボタン": "緊急招集ボタンを押す" (まだできない)' in station.listed_choices(_SENA)
        too_soon = station.chooses(_SENA, "interact", **_PRESS)
        station.tick()
        assert '"緊急招集ボタン": "緊急招集ボタンを押す"\n' in station.listed_choices(_SENA)
        assert "まだできない" not in station.listed_choices(_MORI)
        in_time = station.chooses(_SENA, "interact", **_PRESS)

        assert isinstance(too_soon, ActionRefused)
        assert "さっき話し合いが終わったばかり" in str(too_soon.outcome.noticed)
        assert isinstance(in_time, ActionDone)


class TestMeetingListsOnlyWhatItAllows:
    """話し合いの段階が許さない操作は【選べる操作】に並ばず、選べば今できることを言って断られ、ツールの一覧は段階で変わらないことを保証する (#2511)。"""

    def test_free_time_lists_the_checks_in_the_hall(self, station_drill: WorldDesign) -> None:
        """自由時間に集会室にいるモリの【選べる操作】には、緊急招集ボタンと救急箱への操作が並ぶ。"""
        station = _Station(station_drill)
        station.put(_MORI, "hall")

        listed = station.listed_choices(_MORI)

        assert ("緊急招集ボタン" in listed, "救急箱" in listed) == (True, True)

    def test_meeting_lists_the_ballot_but_not_the_checks(self, station_drill: WorldDesign) -> None:
        """モリが緊急招集ボタンを押して話し合いになると、モリの【選べる操作】には緊急招集ボタンも救急箱も並ばず、追放の投票は並ぶ。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        listed = station.listed_choices(_MORI)

        assert ("緊急招集ボタン" in listed, "救急箱" in listed, "追放の投票" in listed) == (False, False, True)

    def test_choosing_a_check_in_a_meeting_is_refused_with_what_one_can_do(self, station_drill: WorldDesign) -> None:
        """話し合いのあいだにセナが緊急招集ボタンを押そうとすると、共通の断りの文に続けて、話し合いで今できることを言って断られる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "interact", **_PRESS)

        assert isinstance(reply, ActionRefused)
        assert reply.outcome.noticed == TextAboutPeople(
            TextWithUnassignedPeople(
                "今は、それはできなかった。話し合いのあいだにできるのは、話すことと、追放の投票と、待つことだけだ。"
            ),
            {},
        )

    def test_choosing_vote_in_free_time_is_refused_with_what_one_can_do(self, station_drill: WorldDesign) -> None:
        """自由時間にモリが投票を選ぶと、決めごとが開いていなくても「選べるものは無かった」ではなく、自由時間に今できることを言って断られる。"""
        station = _Station(station_drill)

        reply = station.chooses(_MORI, "vote", decision="追放の投票", choice=station.handle_of(_MORI, _KUZE))

        assert isinstance(reply, TurnGuidance)
        assert reply.text == (
            "今は、それはできなかった。"
            "自由時間にできるのは、観測所の中を動くこと、話すこと、物を拾う・置く・渡すこと、点検などの操作だ。"
        )

    def test_misspelled_check_in_a_meeting_is_refused_with_what_one_can_do(self, station_drill: WorldDesign) -> None:
        """話し合いのあいだにセナが「緊急招集ボタソ」と書き違えて操作を選ぶと、並べていない物を「選べる」と案内せず、話し合いで今できることを言って断られる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "interact", target="緊急招集ボタソ", how="緊急招集ボタンを押す")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == (
            "今は、それはできなかった。話し合いのあいだにできるのは、話すことと、追放の投票と、待つことだけだ。"
        )

    def test_object_name_given_to_vote_is_not_sent_to_interact_in_a_meeting(self, station_drill: WorldDesign) -> None:
        """話し合いのあいだにセナが投票の決めごとに「緊急招集ボタン」と書くと、話し合いが並べない「操作する」へは案内せず、決めごとに選べるのは「追放の投票」だと言う。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "vote", decision="緊急招集ボタン")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「緊急招集ボタン」は選べなかった。「決めごと」に選べるのは「追放の投票」。"

    def test_misspelled_target_is_guided_only_to_what_the_stage_lists(self, tmp_path: Path) -> None:
        """話し合いが当番表を読むことだけは許す観測所で、セナが話し合い中に「緊急招集ボタソ」と書き違えると、案内は当番表だけを選べると言い、並べていない緊急招集ボタンを挙げない。"""
        shutil.copytree(_STATION_DRILL.parent / "common", tmp_path / "common")
        written = _STATION_DRILL.read_text(encoding="utf-8").replace(
            "    allowed_actions: [speak, cast_ballot, wait]\n",
            "    allowed_actions: [speak, cast_ballot, wait, { interaction: read_board }]\n",
        )
        (tmp_path / "station.yaml").write_text(written, encoding="utf-8")
        station = _Station(load_scenario(tmp_path / "station.yaml").design)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "interact", target="緊急招集ボタソ", how="緊急招集ボタンを押す")

        assert isinstance(reply, TurnGuidance)
        assert ("「当番表」" in str(reply.text), "緊急招集ボタン" in str(reply.text)) == (True, False)

    def test_tool_definitions_do_not_change_with_the_stage(self, station_drill: WorldDesign) -> None:
        """自由時間に集会室にいるモリと、話し合いになったあとのモリとで、ツールの定義 (名前・説明・引数) は同じ。"""
        station = _Station(station_drill)
        station.put(_MORI, "hall")
        in_free_time = station.tool_definitions(_MORI)
        station.chooses(_MORI, "interact", **_PRESS)

        assert station.tool_definitions(_MORI) == in_free_time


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

    @pytest.mark.parametrize(
        ("remark", "told"),
        [({"say_inline": "セナだ"}, ("添えた一言は、誰にも言わなかった。",)), ({"say_inline": " "}, ()), ({}, ())],
        ids=["remark", "blank", "no_remark"],
    )
    def test_refused_introduction_tells_that_its_remark_was_not_said(
        self, station_drill: WorldDesign, remark: dict[str, str], told: tuple[str, ...]
    ) -> None:
        """名乗ることを許さない段階で一言を添えて名乗ると、断られ、一言を誰にも言わなかったことも本人に伝わる。一言が空白だけか無ければ、断られたことだけが伝わる (#2689)。"""
        station = _Station(station_drill)

        reply = station.chooses(_SENA, "introduce_self", **remark)

        assert isinstance(reply, ActionRefused)
        assert reply.warnings == told

    @pytest.mark.parametrize(
        ("remark", "told"),
        [
            ({"say_inline": "誰か見ていないか"}, ("添えた一言は、誰にも言わなかった。",)),
            (
                {"say_inline": "誰か見ていないか", "until": "朝"},
                ("「待つ」では「until」を指定できないので、使わなかった。", "添えた一言は、誰にも言わなかった。"),
            ),
            ({}, ()),
        ],
        ids=["remark", "remark_and_another_warning", "no_remark"],
    )
    def test_waiting_in_a_stage_without_talk_tells_that_the_remark_was_not_said(
        self, tmp_path: Path, remark: dict[str, str], told: tuple[str, ...]
    ) -> None:
        """話すことを許さない段階で一言を添えて待つと、待つことは確定し、一言を誰にも言わなかったことが本人に伝わる。ほかの警告があれば、その後に並ぶ。一言を添えなければ何も伝わらない (#2689)。"""
        shutil.copytree(_STATION_DRILL.parent / "common", tmp_path / "common")
        original = _STATION_DRILL.read_text(encoding="utf-8")
        assert original.count("[speak, cast_ballot, wait]") == 1
        (tmp_path / "station.yaml").write_text(
            original.replace("[speak, cast_ballot, wait]", "[cast_ballot, wait]"), encoding="utf-8"
        )
        station = _Station(load_scenario(tmp_path / "station.yaml").design)
        station.chooses(_MORI, "interact", **_PRESS)

        reply = station.chooses(_SENA, "wait", **remark)

        assert isinstance(reply, ActionDone)
        assert reply.warnings == told
        assert reply.said == ()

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


class TestVotesForThePersonWhoDiesWhenTheVoteCloses:
    """倒れた人の死の猶予が尽きる巡りに票が締まっても、死んだ人は選ばれず、話し合いは自由時間に戻ることを保証する。

    観測所 v2 は刺すとその場で死ぬので (#2556)、刺すと倒れて、猶予を使い切って死ぬように書き換えた観測所で見る。
    """

    def _mori_falls_and_five_vote_for_her(self, station: _Station) -> None:
        station.put(_KUZE, "hall")
        station.put(_MORI, "hall")
        station.does_to(_KUZE, _MORI, _STRIKE)
        station.chooses(_SENA, "interact", **_PRESS)
        for person in ("sena", "aoi", "hagi", "yura", "saki"):
            station.votes_for(PersonId(person), _MORI)

    def test_meeting_returns_to_free_time_without_ejecting_the_dead(self, tmp_path: Path) -> None:
        """刺すと倒れて猶予 3 で死ぬ観測所で、倒れたモリに 5 人が入れ、誰も話さないまま 3 巡り目にモリが死ぬと同時に票が締まると、モリは「死亡」のまま追放されず、誰も追放されずに自由時間に戻り、同じ時間の経過のうちに話し合いが終わったと届く。"""
        station = _station_where_the_struck_fall(tmp_path, 3)
        self._mori_falls_and_five_vote_for_her(station)

        station.tick(3)

        assert (station.is_dead(_MORI), station.stage(), station.read_by(_SENA)[-2:]) == (
            True,
            "free_time",
            [
                "投票が終わった。票は 1 つも入らなかった。誰も追放されなかった。",
                "話し合いが終わった。各自の持ち場に戻る。",
            ],
        )

    def test_voters_learn_their_ballots_came_back_before_the_result(self, tmp_path: Path) -> None:
        """刺すと倒れて猶予 3 で死ぬ観測所で、モリが死ぬのと同じ巡りに票が締まると、モリに入れたセナには「モリは投票の候補から外れた。…もう一度投票できる。」が、黙ったことの知らせと結果の知らせより先に届く (#2528)。"""
        station = _station_where_the_struck_fall(tmp_path, 3)
        self._mori_falls_and_five_vote_for_her(station)

        station.tick(3)

        assert station.read_by(_SENA)[-4:-1] == [
            _MORI_WITHDRAWN,
            "誰も口を開かなくなった。話し合いは流れ、そこまでの票で決めることになった。",
            "投票が終わった。票は 1 つも入らなかった。誰も追放されなかった。",
        ]

    def test_voters_learn_their_ballots_came_back_while_the_meeting_goes_on(self, tmp_path: Path) -> None:
        """刺すと倒れて猶予 0 で死ぬ観測所で、モリが倒れた巡りに 5 人がモリに入れると、その巡りの終わりにモリが死んでも話し合いは続き、入れたセナには票が戻ったことが届いて入れ直せ、入れていないクゼには届かない (#2528)。"""
        station = _station_where_the_struck_fall(tmp_path, 0)
        self._mori_falls_and_five_vote_for_her(station)

        station.tick()

        assert (station.stage(), station.read_by(_SENA)[-1], _MORI_WITHDRAWN in station.read_by(_KUZE)) == (
            "meeting",
            _MORI_WITHDRAWN,
            False,
        )
        assert isinstance(station.votes_for(_SENA, _KUZE), ActionDone)


_MORI_WITHDRAWN = "モリは投票の候補から外れた。モリに入れた票は戻り、もう一度投票できる。"


def _ejects(station: _Station, keeper: PersonId, presser: PersonId) -> None:
    station.chooses(presser, "interact", **_PRESS)
    for person in _CREW + _KEEPERS:
        if station.outcome_of(person) is None and not station.is_dead(PersonId(person)):
            station.votes_for(PersonId(person), keeper if person != keeper.value else _SAKI)


class TestEndsOfTheGame:
    """インポスターが残らなければクルーの勝ち、生きているクルーがインポスターと同数以下になればインポスターの勝ちで、死んだ人と追放された人の結末は変わらないことを保証する。"""

    def test_ejecting_both_keepers_wins_for_the_crew(self, station_drill: WorldDesign) -> None:
        """クゼとジンを順に追放すると、クルー 6 人は「インポスターを追放した」に決まり、世界が終わる。"""
        station = _Station(station_drill)

        _ejects(station, _KUZE, _MORI)
        station.tick(6)
        _ejects(station, _JIN, _SENA)

        assert {person: station.outcome_of(person) for person in _CREW} == dict.fromkeys(_CREW, "impostors_gone")
        assert (station.outcome_of("kuze"), station.outcome_of("jin"), station.has_ended()) == (
            "ejected",
            "ejected",
            True,
        )

    def test_keepers_win_when_living_crew_fall_to_their_number(self, station_drill: WorldDesign) -> None:
        """クルーが 3 人死んで 3 対 2 のうちは決まらず、4 人目が死んで 2 対 2 になると、生きているクルーは負け、インポスターは勝ち、死んだ 4 人は「死亡」になり、4 人目が死んだ巡りで世界が終わる (#2512)。"""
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
        assert station.has_ended()

    def test_one_keeper_left_wins_against_one_crew(self, station_drill: WorldDesign) -> None:
        """ジンを追放したあと、クルーが 4 人死んで 2 対 1 のうちは決まらず、5 人目が死んで 1 対 1 になるとクゼの勝ちになる。"""
        station = _Station(station_drill)
        _ejects(station, _JIN, _MORI)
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


class TestVoteClosedAsTimePasses:
    """黙ったまま・時間切れで、時間の経過の中で票が締まったとき、結果の効果と、それを読む反応・世界の終わりが同じ時間の経過の中で済むことを保証する (#2534)。"""

    def test_last_keeper_ejected_by_silence_ends_the_world_in_the_same_time_passage(
        self, station_drill: WorldDesign
    ) -> None:
        """ジンを追放したあと、モリだけがクゼに入れて誰も話さず 3 巡り経つと、その時間の経過でクゼが追放され、クルーは「インポスターを追放した」に決まり、世界が終わる。次の巡りの行為を待たない。"""
        station = _Station(station_drill)
        _ejects(station, _JIN, _MORI)
        station.tick(6)
        station.chooses(_SENA, "interact", **_PRESS)
        station.votes_for(_MORI, _KUZE)

        station.tick(3)

        assert (station.outcome_of("kuze"), station.outcome_of("mori"), station.has_ended()) == (
            "ejected",
            "impostors_gone",
            True,
        )

    def test_meeting_closed_by_silence_tells_everyone_it_ended_in_the_same_time_passage(
        self, station_drill: WorldDesign
    ) -> None:
        """モリだけがクゼに入れて誰も話さず 3 巡り経つと、その時間の経過のうちに「話し合いが終わった」がセナに届く。次の巡りに誰かが動くのを待たない。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_MORI, _KUZE)

        station.tick(3)

        assert (station.flag_is_raised("meeting_open"), station.read_by(_SENA)[-1]) == (
            False,
            "話し合いが終わった。各自の持ち場に戻る。",
        )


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


_ALL_SPOTS = ("hall", "corridor", "storage", "machine_room", "observatory", "medbay", "greenhouse", "comms", "fuel_bay")
_CUT_POWER, _SEAL, _FREEZE = "照明を落とす", "隔壁を降ろす", "燃料を凍結させる"
_POWER_WENT_OUT = "観測所の照明が一斉に消えた。配電が落ちている。機関室の主配電盤で復旧できる。"
_THAW = {"target": "解氷弁", "how": "解氷弁を開く準備をする"}
_OIL_FEED = {"target": "送油弁", "how": "送油弁を開く準備をする"}
_INTO_THE_VENT = {"target": "通気口", "how": "通気口に潜り込む"}
_DUST = "格子の縁の埃が乱れている"


class TestTerminalSabotage:
    """インポスターの制御端末の 3 つの妨害が、誰にも見られずに効き、配電と燃料は二人で共通の 25 巡り、隔壁は 10 巡りの間を置くことを保証する。"""

    def test_cutting_the_power_darkens_every_room_without_naming_anyone(self, station_drill: WorldDesign) -> None:
        """集会室でクゼが端末から照明を落とすと、9 か所すべてが暗くなり、目の前のモリには操作したところは届かず、名前の無い停電の知らせだけが届く。"""
        station = _Station(station_drill)

        reply = station.uses_terminal(_KUZE, _CUT_POWER)

        assert isinstance(reply, ActionDone)
        assert {station.lighting_of(spot) for spot in _ALL_SPOTS} == {Lighting.DARK}
        assert station.heard(_MORI) == [_POWER_WENT_OUT]

    def test_nobody_sees_the_terminal_being_used(self, station_drill: WorldDesign) -> None:
        """明るい集会室でクゼが端末から燃料を凍結させても、目の前のモリには何も届かない (端末の操作は誰にも見えない)。"""
        station = _Station(station_drill)

        reply = station.uses_terminal(_KUZE, _FREEZE)

        assert isinstance(reply, ActionDone)
        assert station.heard(_MORI) == []

    def test_main_panel_brings_the_light_back(self, station_drill: WorldDesign) -> None:
        """停電のあと、機関室でハギが主配電盤から配電を復旧すると、9 か所すべてが明るくなり、旗 power_out が下りる。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)
        station.put(_HAGI, "machine_room")

        reply = station.chooses(_HAGI, "interact", target="主配電盤", how="配電を復旧する")

        assert isinstance(reply, ActionDone)
        assert {station.lighting_of(spot) for spot in _ALL_SPOTS} == {Lighting.BRIGHT}
        assert not station.flag_is_raised("power_out")

    def test_restore_power_is_offered_only_while_the_power_is_out(self, station_drill: WorldDesign) -> None:
        """機関室のユラの一覧に「配電を復旧する」は、停電のあいだは出て、ハギが配電を戻したあとは出ない (#2561)。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)
        station.put(_HAGI, "machine_room")
        station.put(_YURA, "machine_room")
        offered_in_the_dark = station.offered_labels(_YURA)

        station.chooses(_HAGI, "interact", target="主配電盤", how="配電を復旧する")

        assert "配電を復旧する" in offered_in_the_dark
        assert "配電を復旧する" not in station.offered_labels(_YURA)

    def test_second_restore_in_the_same_round_says_the_light_was_already_back(self, station_drill: WorldDesign) -> None:
        """停電中に同じ巡りでハギとユラが復旧を選び、ハギが先に確定すると、ユラには「いまできなかった。主配電盤を見ると、照明はもう戻っていた。」と返り、照明が戻ったとは言われない。power_out は下りたまま (#2561)。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)
        station.put(_HAGI, "machine_room")
        station.put(_YURA, "machine_room")

        station.chooses(_HAGI, "interact", target="主配電盤", how="配電を復旧する")
        reply = station.chooses(_YURA, "interact", target="主配電盤", how="配電を復旧する")

        assert isinstance(reply, TurnGuidance)
        assert "「配電を復旧する」は、いまできなかった。主配電盤を見ると、照明はもう戻っていた。" in reply.text
        assert "照明が戻った。" not in reply.text
        assert not station.flag_is_raised("power_out")

    def test_first_sabotage_is_offered_at_once(self, station_drill: WorldDesign) -> None:
        """始まってすぐのクゼの選べる一覧に、端末の 3 つの操作がすべて出る (初めの 1 回は待たない)。"""
        station = _Station(station_drill)

        assert {_CUT_POWER, _SEAL, _FREEZE} <= station.offered_labels(_KUZE)

    @pytest.mark.parametrize("first", [_CUT_POWER, _FREEZE])
    def test_power_and_fuel_share_one_wait_between_the_two(self, station_drill: WorldDesign, first: str) -> None:
        """始まってから 30 巡り後にクゼが照明を落とすか燃料を凍結させると、相方のジンにも照明と燃料の操作に 24 巡りのあいだ「(まだできない)」と付き、25 巡り経つと印が取れる。隔壁の操作はその間も印なしで出る。

        始まってすぐに使うと、まだ使っていない方の操作も「世界の始まりから」の数え方で隠れるので、30 巡り待ってから使う。
        """
        station = _Station(station_drill)
        station.tick(30)
        station.uses_terminal(_KUZE, first)
        if first == _CUT_POWER:
            # 停電のままだと照明の操作は別の前提で隠れるので、配電を戻しておく
            station.put(_HAGI, "machine_room")
            station.chooses(_HAGI, "interact", target="主配電盤", how="配電を復旧する")
        if first == _FREEZE:
            # 凍結のまま 9 巡り経つと世界が終わるので、二人で弁を開けて戻しておく
            station.put(_HAGI, "fuel_bay")
            station.put(_SAKI, "machine_room")
            station.chooses(_HAGI, "interact", **_THAW)
            station.chooses(_SAKI, "interact", **_OIL_FEED)

        station.tick(24)
        assert {_CUT_POWER, _FREEZE, _SEAL} <= station.offered_labels(_JIN)
        assert station.waiting_labels(_JIN) == {_CUT_POWER, _FREEZE}

        station.tick()

        assert {_CUT_POWER, _FREEZE, _SEAL} <= station.offered_labels(_JIN)
        assert station.waiting_labels(_JIN) == set()

    def test_bulkhead_waits_ten_ticks_on_its_own(self, station_drill: WorldDesign) -> None:
        """クゼが隔壁を降ろすと、ジンにも隔壁の操作に 9 巡りのあいだ「(まだできない)」と付き、10 巡り経つと印が取れる。照明の操作はその間も印なしで出る。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _SEAL)

        station.tick(9)
        assert {_SEAL, _CUT_POWER} <= station.offered_labels(_JIN)
        assert station.waiting_labels(_JIN) == {_SEAL}

        station.tick()

        assert _SEAL in station.offered_labels(_JIN)
        assert station.waiting_labels(_JIN) == set()

    def test_power_cannot_be_cut_again_while_it_is_out(self, station_drill: WorldDesign) -> None:
        """停電のあいだは、直後も 25 巡り経っても、ジンの選べる一覧に「照明を落とす」は印つきでも出ない (すでに暗いのに、全員へ停電の知らせを出し直さない。待ってもできないものに「まだ」とは付けない)。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)
        assert _CUT_POWER not in station.offered_labels(_JIN)

        station.tick(25)

        assert _CUT_POWER not in station.offered_labels(_JIN)

    def test_crew_without_the_terminal_has_no_sabotage(self, station_drill: WorldDesign) -> None:
        """端末を持たないクルーのモリの選べる一覧には、端末の操作が 1 つも出ない。"""
        station = _Station(station_drill)

        assert {_CUT_POWER, _SEAL, _FREEZE} & station.offered_labels(_MORI) == set()


class TestBulkhead:
    """隔壁を降ろすと観測室の 2 つの通路が塞がり、4 巡りで自分で上がることを保証する。"""

    def test_bulkhead_closes_both_observatory_doors(self, station_drill: WorldDesign) -> None:
        """クゼが隔壁を降ろすと、観測室と医務室・観測室と通信室の通路が通れなくなり、全員に隔壁が降りた知らせが届く。"""
        station = _Station(station_drill)

        station.uses_terminal(_KUZE, _SEAL)

        assert (station.is_passable("observatory_to_medbay"), station.is_passable("observatory_to_comms")) == (
            False,
            False,
        )
        assert station.heard(_MORI) == ["重い音が響いた。観測室の二つの隔壁が降りている。しばらくすると自動で上がる。"]

    def test_bulkhead_rises_after_four_ticks(self, station_drill: WorldDesign) -> None:
        """隔壁を降ろしてから 3 巡りでは塞がったまま、4 巡り目に 2 つの通路がまた通れるようになる。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _SEAL)

        station.tick(3)
        closed_at_3 = station.is_passable("observatory_to_medbay")
        station.tick()

        assert closed_at_3 is False
        assert (station.is_passable("observatory_to_medbay"), station.is_passable("observatory_to_comms")) == (
            True,
            True,
        )


_SEAL_EFFECT_ON_PASSAGES = """              - raise_flag: bulkhead_sealed
              - change_passage_state: { passage: observatory_to_medbay, state: sealed }
              - change_passage_state: { passage: observatory_to_comms, state: sealed }
"""
_RISE_EFFECT_ON_PASSAGES = """          - lower_flag: bulkhead_sealed
          - change_passage_state: { passage: observatory_to_medbay, state: open }
          - change_passage_state: { passage: observatory_to_comms, state: open }
"""
_BULKHEAD_REACTION = """
reactions:
  bulkhead_follows_the_flag:
    condition: { flag_is_raised: bulkhead_sealed }
    when_becomes_true:
      sequence:
        steps:
          - change_passage_state: { passage: observatory_to_medbay, state: sealed }
          - change_passage_state: { passage: observatory_to_comms, state: sealed }
    when_becomes_false:
      sequence:
        steps:
          - change_passage_state: { passage: observatory_to_medbay, state: open }
          - change_passage_state: { passage: observatory_to_comms, state: open }
"""


def _station_with_bulkhead_as_a_reaction(tmp_path: Path) -> WorldDesign:
    text = _STATION_DRILL.read_text(encoding="utf-8")
    assert text.count(_SEAL_EFFECT_ON_PASSAGES) == 1 and text.count(_RISE_EFFECT_ON_PASSAGES) == 1
    assert "\nreactions:" not in text
    copied = (
        text.replace(_SEAL_EFFECT_ON_PASSAGES, "              - raise_flag: bulkhead_sealed\n")
        .replace(_RISE_EFFECT_ON_PASSAGES, "          - lower_flag: bulkhead_sealed\n")
        .replace(
            "includes: [common/ja_default.yaml]", f"includes: [{_STATION_DRILL.parent / 'common' / 'ja_default.yaml'}]"
        )
        + _BULKHEAD_REACTION
    )
    path = tmp_path / "station_drill_v2_bulkhead_reaction.yaml"
    path.write_text(copied, encoding="utf-8")
    return load_scenario(path).design


class TestBulkheadAsAReaction:
    """観測所 v2 の隔壁を、旗に従って通路を開け閉めする反応で書いた写しでも、世界の最初の一手で隔壁が閉じることを保証する (#2514)。"""

    def test_sealing_as_the_first_move_of_the_world_closes_both_doors(self, tmp_path: Path) -> None:
        """世界が開いてすぐ、最初の一手でクゼが隔壁を降ろすと、反応が観測室の 2 つの通路を塞ぎ、4 巡りで旗が下りるとまた開く。"""
        station = _Station(_station_with_bulkhead_as_a_reaction(tmp_path))

        station.uses_terminal(_KUZE, _SEAL)
        closed = (station.is_passable("observatory_to_medbay"), station.is_passable("observatory_to_comms"))
        station.tick(4)

        assert closed == (False, False)
        assert (station.is_passable("observatory_to_medbay"), station.is_passable("observatory_to_comms")) == (
            True,
            True,
        )


class TestEmergencyButtonDuringTrouble:
    """停電中・凍結中は緊急招集ボタンが断り、倒れている者の知らせは断らないことを保証する。"""

    def test_button_refuses_while_the_fuel_is_freezing(self, station_drill: WorldDesign) -> None:
        """クゼが燃料を凍結させたあと、集会室のモリが緊急招集ボタンを押すと、異常が続いている間は呼べないと断られ、段階は自由時間のまま。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)

        reply = station.chooses(_MORI, "interact", **_PRESS)

        assert isinstance(reply, ActionRefused)
        assert station.stage() == "free_time"

    def test_button_refuses_in_a_blackout_even_by_lantern_light(self, station_drill: WorldDesign) -> None:
        """停電中、ランタンを手に持って集会室のボタンを見つけたモリが押しても、異常が続いている間は呼べないと断られる (灯りが無ければボタン自体が見えない)。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)
        station.put(_MORI, "storage")
        station.chooses(_MORI, "interact", target="非常用ランタンケース", how="ランタンを取り出す")
        station.chooses(_MORI, "hold_item", item="手提げランタン")
        station.put(_MORI, "hall")

        reply = station.chooses(_MORI, "interact", **_PRESS)

        assert isinstance(reply, ActionRefused)
        assert station.stage() == "free_time"

    def test_a_body_can_still_be_reported_while_the_fuel_is_freezing(self, station_drill: WorldDesign) -> None:
        """燃料の凍結中でも、倒れている者を知らせると話し合いが開く。"""
        station = _Station(station_drill)
        station.uses_terminal(_JIN, _FREEZE)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        station.does_to(_SENA, _MORI, _REPORT)

        assert station.stage() == "meeting"


class TestFuelFreeze:
    """燃料を凍結させると警報が 4 度鳴り、9 巡りで発電が止まってクルーが負け、二人で同時に弁を開けるか話し合いが開けば止まることを保証する。"""

    def test_alarms_count_down_to_everyone(self, station_drill: WorldDesign) -> None:
        """クゼが燃料を凍結させてから 8 巡りのあいだに、集会室のモリには 1・3・5・7 巡り目にだけ、残りの持ち時間の警報が 1 つずつ届く。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)

        alarms_by_tick: dict[int, list[str]] = {}
        for tick in range(1, 9):
            before = len(station.heard(_MORI))
            station.tick()
            alarms_by_tick[tick] = [text for text in station.heard(_MORI)[before:] if "ターンぶん" in text]

        assert {tick: alarms for tick, alarms in alarms_by_tick.items() if alarms} == {
            1: [
                "観測所じゅうに警報が鳴った。燃料が凍りはじめている。燃料庫の解氷弁と機関室の送油弁を、二人で同時に開けなければならない。持ち時間は 8 ターンぶん。"
            ],
            3: ["警報が鳴り続けている。燃料の凍結まであと 6 ターンぶん。"],
            5: ["配管の軋む音が大きくなった。あと 4 ターンぶん。"],
            7: ["発電機の回転が落ちはじめた。あと 2 ターンぶん。"],
        }

    def test_gauge_shows_the_ticks_left(self, station_drill: WorldDesign) -> None:
        """凍結させてから 2 巡り経つと、機関室の燃料圧計に「凍結まであと 7 ターンぶん」と見える。凍結の前は何も見えない。"""
        station = _Station(station_drill)
        station.put(_HAGI, "machine_room")
        before = station.scene_of(_HAGI)
        station.uses_terminal(_KUZE, _FREEZE)

        station.tick(2)

        assert "凍結まで" not in before
        assert "凍結まであと 7 ターンぶん" in station.scene_of(_HAGI)

    def test_frozen_for_nine_ticks_loses_for_the_crew(self, station_drill: WorldDesign) -> None:
        """凍結させたまま 9 巡り経つと、生きているクルー 6 人は燃料を守れずに負け、インポスター 2 人は燃料を凍らせて勝ち、世界が終わる。8 巡りではまだ終わらない。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)

        station.tick(8)
        ended_at_8 = station.has_ended()
        station.tick()

        assert ended_at_8 is False
        assert {person: station.outcome_of(person) for person in _CREW} == dict.fromkeys(_CREW, "fuel_lost_by_crew")
        assert {person: station.outcome_of(person) for person in _KEEPERS} == dict.fromkeys(
            _KEEPERS, "fuel_frozen_by_impostors"
        )
        assert station.has_ended()

    def test_two_people_opening_both_valves_together_stop_the_freeze(self, station_drill: WorldDesign) -> None:
        """凍結中に、燃料庫のハギが解氷弁を、機関室のサキが送油弁を同じ巡りに開けると、凍結が止まって警報が止まった知らせが全員に届き、9 巡り経っても世界は終わらない。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)
        station.put(_HAGI, "fuel_bay")
        station.put(_SAKI, "machine_room")

        station.chooses(_HAGI, "interact", **_THAW)
        station.chooses(_SAKI, "interact", **_OIL_FEED)
        station.tick(9)

        assert not station.flag_is_raised("fuel_frozen")
        assert "警報が止まった。二つの弁が開き、配管に熱が戻った。" in station.heard(_MORI)
        assert not station.has_ended()

    def test_second_valve_one_tick_later_still_counts(self, station_drill: WorldDesign) -> None:
        """ハギが解氷弁を開けた次の巡りに、サキが送油弁を開けると、凍結が止まる (旧と同じく、準備した巡りか次の巡りまでなら揃う)。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)
        station.put(_HAGI, "fuel_bay")
        station.put(_SAKI, "machine_room")

        station.chooses(_HAGI, "interact", **_THAW)
        station.tick()
        station.chooses(_SAKI, "interact", **_OIL_FEED)

        assert not station.flag_is_raised("fuel_frozen")

    def test_second_valve_two_ticks_later_is_too_late(self, station_drill: WorldDesign) -> None:
        """ハギが解氷弁を開けてから 2 巡り後にサキが送油弁を開けても、レバーは元に戻っていて凍結は続き、燃料庫のハギに戻った知らせが届く。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)
        station.put(_HAGI, "fuel_bay")
        station.put(_SAKI, "machine_room")

        station.chooses(_HAGI, "interact", **_THAW)
        station.tick(2)
        station.chooses(_SAKI, "interact", **_OIL_FEED)

        assert station.flag_is_raised("fuel_frozen")
        assert "レバーが元に戻った。二人が同じ頃に開けなければ噛み合わない。" in station.heard(_HAGI)

    def test_only_who_opened_a_valve_is_told_the_lever_fell_back(self, station_drill: WorldDesign) -> None:
        """ハギが燃料庫で解氷弁を一人で開けて時間切れになると、戻った知らせはハギにだけ届き、同じ燃料庫のモリにも機関室のサキにも届かない。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _FREEZE)
        station.put(_HAGI, "fuel_bay")
        station.put(_MORI, "fuel_bay")
        station.put(_SAKI, "machine_room")

        station.chooses(_HAGI, "interact", **_THAW)
        station.tick(2)

        fell_back = "レバーが元に戻った。二人が同じ頃に開けなければ噛み合わない。"
        assert [fell_back in station.heard(person) for person in (_HAGI, _MORI, _SAKI)] == [True, False, False]

    def test_the_dead_are_not_told_the_lever_fell_back(self, station_drill: WorldDesign) -> None:
        """燃料庫で倒れて死んだモリには、ハギが一人で開けた解氷弁が戻った知らせは届かない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI, "fuel_bay")
        station.uses_terminal(_JIN, _FREEZE)
        station.put(_HAGI, "fuel_bay")

        station.chooses(_HAGI, "interact", **_THAW)
        station.tick(2)

        assert "レバーが元に戻った。二人が同じ頃に開けなければ噛み合わない。" not in station.heard(_MORI)

    def test_valves_are_offered_only_while_frozen(self, station_drill: WorldDesign) -> None:
        """燃料庫のハギの選べる一覧に、解氷弁の操作は凍結の前には出ず、凍結中には出る。"""
        station = _Station(station_drill)
        station.put(_HAGI, "fuel_bay")
        before = station.offered_labels(_HAGI)

        station.uses_terminal(_KUZE, _FREEZE)

        assert ("解氷弁を開く準備をする" in before, "解氷弁を開く準備をする" in station.offered_labels(_HAGI)) == (
            False,
            True,
        )

    def test_a_meeting_stops_the_freeze(self, station_drill: WorldDesign) -> None:
        """凍結中に倒れている者が知らされて話し合いが開くと、凍結が止まり、凍結が止まった知らせが全員に届く。"""
        station = _Station(station_drill)
        station.uses_terminal(_JIN, _FREEZE)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        station.does_to(_SENA, _MORI, _REPORT)

        assert not station.flag_is_raised("fuel_frozen")
        assert "凍結は止まった。配管に熱が戻っている。" in station.heard(_SAKI)


class TestVents:
    """インポスターだけが観測室と物資庫の通気口を行き来でき、出入りは居合わせた人に見え、出た側の格子に 5 巡りのあいだ跡が残ることを保証する。"""

    def test_keeper_crawls_to_the_other_room(self, station_drill: WorldDesign) -> None:
        """観測室のクゼが通気口に潜り込むと物資庫に出て、観測室のモリには入ったところが、物資庫のアオイには出てきたところが届く。"""
        station = _Station(station_drill)
        station.put(_KUZE, "observatory")
        station.put(_MORI, "observatory")
        station.put(_AOI, "storage")

        reply = station.chooses(_KUZE, "interact", **_INTO_THE_VENT)

        assert isinstance(reply, ActionDone)
        assert station.spot_of(_KUZE) == "storage"
        assert station.heard(_MORI) == ["{actor}がベントを開けて中に入った。"]
        assert station.heard(_AOI) == ["ベントが開いて{actor}が中から出てきた。"]

    def test_crew_cannot_open_the_vent(self, station_drill: WorldDesign) -> None:
        """物資庫のクルーのアオイが通気口に潜り込もうとすると断られ、物資庫に残る。"""
        station = _Station(station_drill)
        station.put(_AOI, "storage")

        reply = station.chooses(_AOI, "interact", target="通気口", how="通気口に潜り込む")

        assert isinstance(reply, ActionRefused)
        assert station.spot_of(_AOI) == "storage"

    def test_dust_shows_for_five_ticks_on_the_side_left_from(self, station_drill: WorldDesign) -> None:
        """照明の点いた観測室でクゼが通気口を使うと、観測室のモリの場面に 5 巡り目までは埃の乱れが見え、6 巡り目には消える。"""
        station = _Station(station_drill)
        station.put(_KUZE, "observatory")
        station.chooses(_KUZE, "interact", **_INTO_THE_VENT)
        station.put(_MORI, "observatory")

        station.tick(5)
        at_5 = station.scene_of(_MORI)
        station.tick()

        assert _DUST in at_5
        assert _DUST not in station.scene_of(_MORI)

    def test_dust_is_not_seen_in_the_dark(self, station_drill: WorldDesign) -> None:
        """停電中にクゼが観測室の通気口を使うと、灯りを持たない観測室のモリの場面に通気口は出るが、埃の乱れは見えない。"""
        station = _Station(station_drill)
        station.uses_terminal(_JIN, _CUT_POWER)
        station.put(_KUZE, "observatory")
        station.chooses(_KUZE, "interact", **_INTO_THE_VENT)
        station.put(_MORI, "observatory")

        scene = station.scene_of(_MORI)

        assert '"通気口"' in scene
        assert _DUST not in scene

    def test_dust_is_seen_by_lantern_light_in_a_blackout(self, station_drill: WorldDesign) -> None:
        """停電中にクゼが観測室の通気口を使っても、ランタンを手に持って観測室に来たモリの場面には埃の乱れが見える (旧の requires_light と同じ)。"""
        station = _Station(station_drill)
        station.uses_terminal(_JIN, _CUT_POWER)
        station.put(_KUZE, "observatory")
        station.chooses(_KUZE, "interact", **_INTO_THE_VENT)
        station.put(_MORI, "storage")
        station.chooses(_MORI, "interact", target="非常用ランタンケース", how="ランタンを取り出す")
        station.chooses(_MORI, "hold_item", item="手提げランタン")
        station.put(_MORI, "observatory")

        assert _DUST in station.scene_of(_MORI)


_CALLED_TO_THE_DEAD = "モリが緊急招集をかけた。集会室に人が集まった。"
_CALLED = (
    "モリが緊急招集をかけた。集会室に集まったが、アオイの姿は無かった。ここでできるのは、話すことと投票だけになった。"
)


class TestMeetingNoticesReachEveryone:
    """招集した人の名前・票を入れたときの残りの人数・投票の結果が、観測所の誰に届くかを保証する (#2503)。"""

    def test_pressing_the_button_names_the_caller_to_everyone_in_the_world(self, station_drill: WorldDesign) -> None:
        """アオイが死んだあとモリが集会室で緊急招集ボタンを押すと、機関室にいたハギに「モリが緊急招集をかけた。集会室に集まったが、アオイの姿は無かった。…」が届き、物資庫で死んで去ったアオイにも、自分の名前を外した「モリが緊急招集をかけた。集会室に人が集まった。」が届く。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _AOI)
        station.tick()
        station.put(_HAGI, "machine_room")

        station.chooses(_MORI, "interact", **_PRESS)

        assert (_CALLED in station.read_by(_HAGI), _CALLED_TO_THE_DEAD in station.read_by(_AOI)) == (True, True)

    def test_reporting_a_body_names_the_reporter_with_its_own_words(self, station_drill: WorldDesign) -> None:
        """セナが物資庫で死んだモリを知らせると、機関室のハギに「セナが倒れている者を見つけたと知らせた。…」が届き、緊急招集の文は届かない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")
        station.put(_HAGI, "machine_room")

        station.does_to(_SENA, _MORI, _REPORT)

        read = station.read_by(_HAGI)
        assert (
            "セナが倒れている者を見つけたと知らせた。集会室に集まったが、モリの姿は無かった。ここでできるのは、話すことと投票だけになった。"
            in read
        )
        assert not any("緊急招集をかけた" in text for text in read)

    def test_a_ballot_tells_the_other_voters_how_many_are_left(self, station_drill: WorldDesign) -> None:
        """アオイが死んで去ったあとの話し合いでモリが票を入れると、生きているセナに「まだ 6 人が投票していない。」が届き、投票しないアオイと、入れた本人のモリには届かない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _AOI)
        station.tick()
        station.chooses(_MORI, "interact", **_PRESS)

        station.votes_for(_MORI, _KUZE)

        left = "まだ 6 人が投票していない。"
        assert (left in station.read_by(_SENA), left in station.read_by(_AOI), left in station.read_by(_MORI)) == (
            True,
            False,
            False,
        )

    def test_majority_result_reaches_the_living_and_the_departed_with_who_voted_for_whom(
        self, station_drill: WorldDesign
    ) -> None:
        """アオイが死んで去ったあと、4 人がクゼに、2 人がジンに入れ、ジンが棄権せずサキに入れると、セナにも去ったアオイにも、票の多い順の集計・追放された人・誰が誰に入れたかが 1 つの知らせで届く。セナの文でだけ、セナは「あなた」になる。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _AOI)
        station.tick()
        station.chooses(_MORI, "interact", **_PRESS)

        for person in (_MORI, _SENA, _HAGI, _YURA):
            station.votes_for(person, _KUZE)
        for person in (_SAKI, _KUZE):
            station.votes_for(person, _JIN)
        station.votes_for(_JIN, _SAKI)

        result = (
            "投票が終わった。クゼ 4 票、ジン 2 票、サキ 1 票。クゼが追放された。"
            "ハギ→クゼ、モリ→クゼ、{sena}→クゼ、ユラ→クゼ、クゼ→ジン、サキ→ジン、ジン→サキ。"
        )
        assert (
            result.format(sena="あなた") in station.read_by(_SENA),
            result.format(sena="セナ") in station.read_by(_AOI),
        ) == (True, True)

    def test_tied_result_says_no_one_was_ejected(self, station_drill: WorldDesign) -> None:
        """3 人がクゼに、3 人がジンに入れ、ハギとジンが棄権して並ぶと「投票が終わった。ジン 3 票、クゼ 3 票、棄権 2 票。誰も追放されなかった。」に、誰が誰に入れたかと棄権した 2 人が続けてセナに届く。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        for person in (_MORI, _SENA, _AOI):
            station.votes_for(person, _KUZE)
        for person in (_YURA, _SAKI, _KUZE):
            station.votes_for(person, _JIN)
        for person in (_HAGI, _JIN):
            station.chooses(person, "vote", decision="追放の投票")

        assert (
            "投票が終わった。ジン 3 票、クゼ 3 票、棄権 2 票。誰も追放されなかった。"
            "クゼ→ジン、サキ→ジン、ユラ→ジン、アオイ→クゼ、モリ→クゼ、あなた→クゼ、ハギ・ジンは棄権。"
        ) in station.read_by(_SENA)

    def test_meeting_lapsing_without_ballots_says_none_were_cast_after_the_lapse(
        self, station_drill: WorldDesign
    ) -> None:
        """誰も票を入れずに話し合いが黙って流れると、「誰も口を開かなくなった。…」のあとに「投票が終わった。票は 1 つも入らなかった。誰も追放されなかった。」が届き、誰が誰に入れたかの行は付かない。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        station.lets_the_meeting_lapse()

        read = station.read_by(_SENA)
        lapsed = read.index("誰も口を開かなくなった。話し合いは流れ、そこまでの票で決めることになった。")
        assert read[lapsed + 1] == "投票が終わった。票は 1 つも入らなかった。誰も追放されなかった。"


class TestChoosingAnOperationThatIsHidden:
    """伏せた操作を名前で選ぶと、返る文が選んだ物・人の名前と断る理由を言い、伏せた操作を【選べる操作】に出さないまま次の手へ移れることを保証する (#2539)。"""

    def test_check_of_another_duty_beside_a_body_names_the_check_and_why(self, station_drill: WorldDesign) -> None:
        """気象担当のモリが、倒れたユラのいる燃料庫で栽培担当の加温系燃料計を (操作の名前を書き違えて) 選ぶと、「選んだ人」とは言わず、計器の名前と担当でないことを言ってから、選べるユラを並べる。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _YURA, "fuel_bay")
        station.put(_KUZE, "storage")
        station.put(_MORI, "fuel_bay")

        reply = station.chooses(_MORI, "interact", target="加温系燃料計", how="燃料残量を照合する")

        assert isinstance(reply, TurnGuidance)
        assert _as_read(reply.text) == (
            "「加温系燃料計」には、いまできる操作が無かった。その点検は自分の担当ではなかった。"
            "「相手」(物も人も)に選べるのは「ユラ」。"
        )

    def test_check_of_another_duty_with_nothing_offered_names_the_check_and_why(
        self, station_drill: WorldDesign
    ) -> None:
        """気象担当のモリが、ほかに誰もいない燃料庫で加温系燃料計を選ぶと、「選べるものは無かった」ではなく、計器の名前と担当でないことを言う。"""
        station = _Station(station_drill)
        station.put(_MORI, "fuel_bay")

        reply = station.chooses(_MORI, "interact", target="加温系燃料計", how="燃料残量を照合する")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「加温系燃料計」には、いまできる操作が無かった。その点検は自分の担当ではなかった。"

    def test_summary_of_a_hidden_check_keeps_the_named_check(self, station_drill: WorldDesign) -> None:
        """ほかに誰もいない燃料庫でモリが加温系燃料計を選ぶと、本人の行動の要約にも、書いた計器と操作の名前が「「操作する」で「加温系燃料計」「燃料残量を照合する」を選んだ」と残る。"""
        station = _Station(station_drill)
        station.put(_MORI, "fuel_bay")

        reply = station.chooses(_MORI, "interact", target="加温系燃料計", how="燃料残量を照合する")

        assert isinstance(reply, TurnGuidance)
        assert reply.summary == "「操作する」で「加温系燃料計」「燃料残量を照合する」を選んだ"

    def test_shared_check_finished_by_someone_else_says_it_is_done(self, station_drill: WorldDesign) -> None:
        """セナが救急箱の点検を 3 手順済ませたあと、サキが同じ操作を選ぶと、救急箱への「救急箱を点検する」はいまできず、点検はもう終わっていたと言ってから、集会室で選べる物を並べる。"""
        station = _Station(station_drill)
        station.checks_three_times(_SENA, "hall", "救急箱", "救急箱を点検する")
        station.put(_SAKI, "hall")

        reply = station.chooses(_SAKI, "interact", target="救急箱", how="救急箱を点検する")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == (
            "「救急箱」に「救急箱を点検する」は、いまできなかった。救急箱の点検はもう終わっていた。"
            "「相手」(物も人も)に選べるのは「当番表」「緊急招集ボタン」「気象記録簿」。"
        )

    def test_own_duty_check_already_finished_says_it_is_done(self, station_drill: WorldDesign) -> None:
        """気象担当のモリが風向風速計の較正を 3 手順済ませたあと、もう一度選ぶと、担当でないとは言わず、点検はもう終わっていたと言う。"""
        station = _Station(station_drill)
        station.checks_three_times(_MORI, "observatory", "風向風速計", "風向風速計を較正する")

        reply = station.chooses(_MORI, "interact", **_CALIBRATE)

        assert isinstance(reply, TurnGuidance)
        assert "風向風速計の点検はもう終わっていた。" in _as_read(reply.text)
        assert "担当ではなかった" not in _as_read(reply.text)

    def test_strike_before_the_wait_is_over_is_told_only_why(self, station_drill: WorldDesign) -> None:
        """クゼがユラを襲ったあと、間を置かずにモリを「人を襲う」で選ぶと、一覧に並ぶ操作なので、選び直しの案内は付かず、まだ間を置かなければならないとだけ言う (#2702)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _YURA)
        station.put(_MORI, "storage")

        reply = station.does_to(_KUZE, _MORI, _STRIKE)

        assert isinstance(reply, ActionRefused)
        assert reply.outcome.noticed == TextAboutPeople(
            TextWithUnassignedPeople("まだ間を置かなければ、次は襲えなかった。"), {}
        )

    def test_crew_choosing_to_strike_learns_nothing_about_the_target(self, station_drill: WorldDesign) -> None:
        """クルーのモリが、インポスターのクゼにもクルーのセナにも「人を襲う」を選ぶと、どちらにも同じ「そんな真似はできなかった。」が返り、相手の側は分からない。"""
        station = _Station(station_drill)
        for person in (_MORI, _KUZE, _SENA):
            station.put(person, "storage")

        toward_keeper = _as_read(station.does_to(_MORI, _KUZE, _STRIKE).text)
        toward_crew = _as_read(station.does_to(_MORI, _SENA, _STRIKE).text)

        assert toward_keeper.startswith("「クゼ」に「人を襲う」は、いまできなかった。そんな真似はできなかった。")
        assert toward_crew.startswith("「セナ」に「人を襲う」は、いまできなかった。そんな真似はできなかった。")

    def test_person_with_hidden_operations_of_different_reasons_is_named_without_a_reason(
        self, station_drill: WorldDesign
    ) -> None:
        """襲うのも知らせるのも伏せられたモリを、クルーのセナがどちらでもない操作の名前で選ぶと、理由が 2 つに分かれるので、モリの名前といまできる操作が無いことだけを言う。"""
        station = _Station(station_drill)
        station.put(_MORI, "storage")
        station.put(_SENA, "storage")

        reply = station.does_to(_SENA, _MORI, "刺す")

        assert isinstance(reply, TurnGuidance)
        read = _as_read(reply.text)
        assert read.startswith("「モリ」には、いまできる操作が無かった。「相手」(物も人も)に選べるのは")
        assert ("そんな真似" in read, "報告することは何もなかった" in read) == (False, False)

    def test_terminal_operation_hidden_beside_an_offered_one_says_why_and_lists_the_offered(
        self, station_drill: WorldDesign
    ) -> None:
        """クゼが照明を落としたあと、もう一度「照明を落とす」を選ぶと、端末がまだ受け付けないと言ってから、一覧に並ぶ操作を印ごと並べる。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)

        reply = station.uses_terminal(_KUZE, _CUT_POWER)

        assert isinstance(reply, TurnGuidance)
        assert reply.text == (
            "「制御端末」に「照明を落とす」は、いまできなかった。端末はまだ操作を受け付けなかった。"
            "「操作」に選べるのは「隔壁を降ろす」「燃料を凍結させる」 (まだできない)。"
        )

    def test_unknown_operation_on_an_object_with_an_offered_one_is_told_as_before(
        self, station_drill: WorldDesign
    ) -> None:
        """照明を落としたあとのクゼが、端末に無い「配電を落とす」を選ぶと、端末には選べる操作があるので伏せた操作の理由は言わず、書き違えとして、一覧に並ぶ操作を印ごと並べる。"""
        station = _Station(station_drill)
        station.uses_terminal(_KUZE, _CUT_POWER)

        reply = station.uses_terminal(_KUZE, "配電を落とす")

        assert isinstance(reply, TurnGuidance)
        assert (
            reply.text
            == "「配電を落とす」は選べなかった。「操作」に選べるのは「隔壁を降ろす」「燃料を凍結させる」 (まだできない)。"
        )

    def test_hidden_check_is_not_listed(self, station_drill: WorldDesign) -> None:
        """気象担当のモリの燃料庫の【選べる操作】には、伏せた加温系燃料計の操作が並ばない。"""
        station = _Station(station_drill)
        station.put(_MORI, "fuel_bay")

        assert "加温系燃料計" not in station.listed_choices(_MORI)

    def test_meeting_refusal_comes_before_the_hidden_reason(self, station_drill: WorldDesign) -> None:
        """話し合いのあいだに燃料庫のモリが加温系燃料計を選ぶと、担当でないことは言わない (段階が許さないことが先に効く)。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.put(_MORI, "fuel_bay")

        reply = station.chooses(_MORI, "interact", target="加温系燃料計", how="加温系の燃料残量を照合する")

        assert isinstance(reply, TurnGuidance)
        assert "担当ではなかった" not in _as_read(reply.text)


class TestWhatTheEjectionVoteTellsAboutAbstaining:
    """追放の投票で棄権のしかたが、【選べる操作】の行にも、選び先を書き違えたときの返事にも、同じ言い方で届くことを保証する (#2555)。"""

    def test_vote_row_ends_with_how_to_abstain(self, station_drill: WorldDesign) -> None:
        """招集のあとのハギの【選べる操作】の投票の行は、選べる 8 人のあとに「(choice を省くと棄権)」で終わる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)

        table = _tools_of(station, _HAGI).candidate_table()
        assert table is not None and table.text.splitlines()[0] == (
            'vote "追放の投票": "モリ", "セナ", "クゼ", "アオイ", "ハギ", "ユラ", "ジン", "サキ" (choice を省くと棄権)'
        )

    def test_writing_abstain_as_the_choice_is_answered_with_how_to_abstain(self, station_drill: WorldDesign) -> None:
        """ハギがツールの呼び出しで choice に「棄権」と書くと、選べる 8 人のあとに「(choice を省くと棄権)」を添えて断られる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        move = _tools_of(station, _HAGI).move_from(
            call_id="call", tool_name="vote", arguments={"decision": "追放の投票", "choice": "棄権"}
        )
        assert move is not None

        reply = station.chooses(_HAGI, "vote", **dict(move.arguments))

        assert isinstance(reply, TurnGuidance)
        assert _as_read(reply.text) == (
            "「選び先」に選んだ人は選べなかった。「選び先」に選べるのは"
            "「モリ」「セナ」「クゼ」「アオイ」「ハギ」「ユラ」「ジン」「サキ」 (choice を省くと棄権)。"
        )


class TestVotingAgainByName:
    """投票を済ませた人が、名前で票の先を書いてもう一度投票すると、選べないと言われず、もう票を入れていたと返ることを保証する (#2539、#2699)。"""

    def test_second_ballot_written_by_name_is_told_as_already_cast(self, station_drill: WorldDesign) -> None:
        """セナがクゼに投票したあと、ツールの呼び出しで choice に「ジン」と書くと、「もう票を入れていた。」だけが返る。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_SENA, _KUZE)
        move = _tools_of(station, _SENA).move_from(
            call_id="call", tool_name="vote", arguments={"decision": "追放の投票", "choice": "ジン"}
        )
        assert move is not None

        reply = station.chooses(_SENA, "vote", **dict(move.arguments))

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "もう票を入れていた。"

    def test_own_vote_for_oneself_is_written_as_you(self, station_drill: WorldDesign) -> None:
        """セナが自分に投票すると、「あなたの票」には名前ではなく「あなた」と出る (D2584)。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_SENA, _SENA)

        assert "\nあなたの票:\n  追放の投票: あなた に入れた。入れ直しはできない。" in station.surroundings_read_by(
            _SENA
        )

    def test_own_vote_is_not_quoted_because_it_cannot_be_written_again(self, station_drill: WorldDesign) -> None:
        """セナがジンに入れたあとの「あなたの票」の行は、入れ直せず引数に書けないので、選び先に "" を付けない (#2742)。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_SENA, PersonId("jin"))

        assert "\nあなたの票:\n  追放の投票: ジン に入れた。入れ直しはできない。" in station.surroundings_read_by(_SENA)


def _tools_of(station: _Station, person: PersonId) -> ActionTools:
    choices = OfferActionChoices(station.scope, station.design)(OfferActionChoicesCommand(person))
    return ActionTools(choices, OfferedBeingTools(), name_for, recall_limit=3)


class TestMeetingNamesAndCarriesOutTheDead:
    """招集がかかると、そのとき死んでいる人の名前だけが全員に届き、亡骸が運び出されて場面にも一覧にも出なくなることを保証する (#2569)。"""

    def test_report_names_everyone_dead_at_the_time(self, station_drill: WorldDesign) -> None:
        """クゼがモリを、ジンがセナを刺したあと、ハギがモリを知らせると、アオイに「ハギが倒れている者を見つけたと知らせた。集会室に集まったが、モリ・セナの姿は無かった。…」が届く。知らせていないセナも並ぶ。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA, "fuel_bay")
        station.put(_HAGI, "storage")

        station.does_to(_HAGI, _MORI, _REPORT)

        assert (
            "ハギが倒れている者を見つけたと知らせた。集会室に集まったが、モリ・セナの姿は無かった。"
            "ここでできるのは、話すことと投票だけになった。"
        ) in station.read_by(_AOI)

    def test_the_dead_hear_no_name_of_the_missing(self, station_drill: WorldDesign) -> None:
        """クゼがモリを、ジンがセナを刺したあとハギがモリを知らせると、死んだモリにもセナにも「…集会室に人が集まった。」だけが届き、姿の無い人の名前は、自分のものもほかの人のものも届かない (#2636)。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _struck_down(station, _JIN, _SENA, "fuel_bay")
        station.put(_HAGI, "storage")
        station.observations.by_person.clear()

        station.does_to(_HAGI, _MORI, _REPORT)

        told = "ハギが倒れている者を見つけたと知らせた。集会室に人が集まった。"
        for dead in (_MORI, _SENA):
            assert [text for text in station.read_by(dead) if "集会室に" in text] == [told]

    def test_button_with_no_one_dead_says_everyone_gathered(self, station_drill: WorldDesign) -> None:
        """誰も死んでいないときにモリがボタンを押すと、セナに「モリが緊急招集をかけた。集会室に全員が集まった。ここでできるのは、話すことと投票だけになった。」が届く。"""
        station = _Station(station_drill)

        station.chooses(_MORI, "interact", **_PRESS)

        assert (
            "モリが緊急招集をかけた。集会室に全員が集まった。ここでできるのは、話すことと投票だけになった。"
            in station.read_by(_SENA)
        )

    def test_the_dead_are_named_again_but_the_ejected_are_not(self, station_drill: WorldDesign) -> None:
        """モリが死んだあとの話し合いでクゼが追放され、6 巡り後にセナがボタンを押すと、アオイに「…集会室に集まったが、モリの姿は無かった。…」が届き、クゼの名前は無い。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        _ejects(station, _KUZE, _AOI)
        station.tick(6)
        station.observations.by_person.clear()

        station.chooses(_SENA, "interact", **_PRESS)

        assert (
            "セナが緊急招集をかけた。集会室に集まったが、モリの姿は無かった。ここでできるのは、話すことと投票だけになった。"
            in station.read_by(_AOI)
        )

    def test_the_carried_out_body_leaves_the_list_and_the_view_beyond(self, station_drill: WorldDesign) -> None:
        """物資庫で死んだモリは、招集の前は物資庫の一覧に「"モリ" (死亡している)」、連絡通路から「倒れているモリが見える」と出て、話し合いが終わったあとはどちらにも出ない。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)

        def seen() -> tuple[bool, bool]:
            station.put(_SENA, "storage")
            station.put(_AOI, "corridor")
            return (
                '"モリ" (死亡している)' in station.surroundings_read_by(_SENA),
                "倒れているモリが見える" in station.surroundings_read_by(_AOI),
            )

        before = seen()
        station.does_to(_SENA, _MORI, _REPORT)
        station.lets_the_meeting_lapse()

        assert (before, seen()) == ((True, True), (False, False))

    def test_arriving_after_the_meeting_does_not_find_the_body(self, station_drill: WorldDesign) -> None:
        """クゼがモリを刺して話し合いが終わったあと、セナのいる物資庫へジンが観測室から通気口で出ると、着いた場面は「ここにはセナがいる。」で、「モリが倒れたまま、息をしていない。」は続かない。"""
        station = _Station(station_drill)
        station.shows_surroundings_on_arrival()
        _struck_down(station, _KUZE, _MORI)
        station.chooses(_AOI, "interact", **_PRESS)
        station.lets_the_meeting_lapse()
        station.put(_JIN, "observatory")
        station.put(_SENA, "storage")
        station.observations.by_person.clear()

        assert isinstance(station.chooses(_JIN, "interact", **_INTO_THE_VENT), ActionDone)

        read = station.read_by(_JIN)
        assert "ここにはセナがいる。" in read
        assert not any("モリ" in text for text in read)


class TestBodySeenBeyondAPassageIsToldWithItsPlace:
    """通路の説明に自分のいる場所の名前が入っていても、向こうに見える遺体がどの場所にあるかを名前で書くことを保証する (#2590)。"""

    def test_mori_in_the_storage_reads_that_hagi_lies_in_the_machine_room(self, station_drill: WorldDesign) -> None:
        """機関室にセナと倒れたハギがいると、物資庫のモリの「機関室の渡り」の行は、通路の説明の後ろに「機関室に、セナの姿と、倒れているハギが見える」と続く。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _HAGI, "machine_room")
        station.put(_KUZE, "hall")
        station.put(_SENA, "machine_room")
        station.put(_MORI, "storage")

        assert (
            '  - 機関室の渡り → "機関室"（通行可） — 機関室から物資庫へ抜ける短い渡り。'
            "  機関室に、セナの姿と、倒れているハギが見える"
        ) in station.surroundings_read_by(_MORI).splitlines()


class TestReaderIsCalledYou:
    """文の中の人がその文を読む本人なら、どの種類の文でも名前ではなく「あなた」と読め、ほかの人には名前のままで、選ぶ候補の名前は変わらないことを保証する (#2584)。"""

    def test_the_caller_reads_you_called_the_meeting(self, station_drill: WorldDesign) -> None:
        """モリが緊急招集ボタンを押すと、モリには「あなたが緊急招集をかけた。…」、セナには「モリが緊急招集をかけた。…」が届く。"""
        station = _Station(station_drill)

        station.chooses(_MORI, "interact", **_PRESS)

        called = "が緊急招集をかけた。集会室に全員が集まった。ここでできるのは、話すことと投票だけになった。"
        assert [text for text in station.read_by(_MORI) if "緊急招集" in text] == [f"あなた{called}"]
        assert f"モリ{called}" in station.read_by(_SENA)

    def test_the_reported_dead_reads_you_were_found(self, station_drill: WorldDesign) -> None:
        """セナが物資庫で死んだモリを知らせると、モリには「セナが倒れているあなたを見つけ、皆に知らせた。」が届く。"""
        station = _Station(station_drill)
        _struck_down(station, _KUZE, _MORI)
        station.put(_SENA, "storage")

        station.does_to(_SENA, _MORI, _REPORT)

        assert "セナが倒れているあなたを見つけ、皆に知らせた。" in station.read_by(_MORI)

    def test_voters_and_choices_read_you_in_the_ballots(self, station_drill: WorldDesign) -> None:
        """モリがクゼに、クゼがモリに、セナがセナ自身に入れて話し合いが閉じると、モリとセナのそれぞれに、集計と内訳の自分だけが「あなた」になった結果が届く。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        station.votes_for(_MORI, _KUZE)
        station.votes_for(_KUZE, _MORI)
        station.votes_for(_SENA, _SENA)

        station.lets_the_meeting_lapse()

        assert (
            "投票が終わった。クゼ 1 票、あなた 1 票、セナ 1 票。誰も追放されなかった。"
            "あなた→クゼ、クゼ→あなた、セナ→セナ。"
        ) in station.read_by(_MORI)
        assert (
            "投票が終わった。クゼ 1 票、モリ 1 票、あなた 1 票。誰も追放されなかった。"
            "モリ→クゼ、クゼ→モリ、あなた→あなた。"
        ) in station.read_by(_SENA)

    def test_the_ejected_and_the_winners_read_you_in_their_outcome(self, station_drill: WorldDesign) -> None:
        """クゼとジンを順に追放すると、クゼには「あなたは投票で追放され、…」、サキには「…あなたたちクルーの勝ちだ。」が届き、どちらの結末の文にも自分の名前は無い。"""
        station = _Station(station_drill)

        _ejects(station, _KUZE, _MORI)
        station.tick(6)
        _ejects(station, _JIN, _SENA)

        assert [text for text in station.read_by(_KUZE) if "この場から退いた" in text] == [
            "あなたは投票で追放され、この場から退いた。"
        ]
        assert [text for text in station.read_by(_SAKI) if "勝ちだ" in text] == [
            "インポスターは一人も残っていない。あなたたちクルーの勝ちだ。"
        ]

    def test_the_one_spoken_to_reads_toward_you(self, station_drill: WorldDesign) -> None:
        """集会室でモリがセナに向かって話すと、セナには「モリがあなたに向かって「…」と言った。」、サキには「モリがセナに向かって「…」と言った。」と聞こえる。"""
        station = _Station(station_drill)
        for person in (_MORI, _SENA, _SAKI):
            station.put(person, "hall")

        reply = station.chooses(
            _MORI, "speak", content="聞いて", to=station.handle_of(_MORI, _SENA), reach="ふつうの声で話す"
        )

        assert isinstance(reply, ActionDone)
        assert "モリがあなたに向かって「聞いて」と言った。" in station.read_by(_SENA)
        assert "モリがセナに向かって「聞いて」と言った。" in station.read_by(_SAKI)

    def test_voting_for_oneself_is_chosen_by_name_and_recorded_as_you(self, station_drill: WorldDesign) -> None:
        """投票の候補にはジン自身も「ジン」の名前で並び、ツールに「ジン」と書いて選べて、行動の記録だけが「「あなた」へ投票した」になる。"""
        station = _Station(station_drill)
        station.chooses(_MORI, "interact", **_PRESS)
        tools = _tools_of(station, _JIN)
        move = tools.move_from(call_id="call", tool_name="vote", arguments={"decision": "追放の投票", "choice": "ジン"})
        table = tools.candidate_table()
        assert move is not None and table is not None

        reply = station.chooses(_JIN, "vote", **dict(move.arguments))

        assert isinstance(reply, ActionDone)
        told = DescribeActionTaken(_WORLD, station.scope, station.design, half_hour_ticks_from_midnight())(
            DescribeActionTakenCommand(reply, "call")
        )
        assert ('"ジン"' in table.text, "あなた" in table.text) == (True, False)
        assert isinstance(told.taken.action_summary, TextWithPeople)
        assert text_naming_people(told.taken.action_summary) == "「あなた」へ投票した"
