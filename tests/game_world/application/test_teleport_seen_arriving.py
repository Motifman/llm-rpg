"""瞬間移動の効果に書いた着いたところの見え方 (seen_arriving) が、着いた先にいた人に、ふつうの目撃と同じ決まりで届くことを、小さな観測所のシナリオで保証する (#2487)。"""

from __future__ import annotations

import shutil
from pathlib import Path

from ai_rpg_world.being.contract import AgentMove, Observation, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionDone
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, PersonId, SpotId, WorldId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_COMMON = Path(__file__).parents[1] / "infrastructure" / "scenario" / "data" / "common_for_tests.yaml"
_WORLD = WorldId("world")
_HARU, _MIO, _SORA = PersonId("haru"), PersonId("mio"), PersonId("sora")

_CRAWLED_OUT = "{actor}が通気口から這い出してきた。"
_SOMETHING_CRAWLED_OUT = "通気口のあたりで、何かが這い出してきた。"
_METAL_SCRAPED = "金属の擦れる音がした。"

_SEEN_AND_HEARD = (
    f', seen_arriving: {{ witness: {{ clear: "{_CRAWLED_OUT}", dim: {_SOMETHING_CRAWLED_OUT} }},'
    f" sound: {{ loudness: normal, clear: {_METAL_SCRAPED}, muffled: どこかで金属が擦れた。 }} }}"
)
_SEEN_ONLY = (
    f', seen_arriving: {{ witness: {{ clear: "{_CRAWLED_OUT}", dim: {_SOMETHING_CRAWLED_OUT} }}, sound: null }}'
)
_NOT_WRITTEN = ""


def _observatory(machine_room_lighting: str, seen_arriving: str) -> str:
    return f"""
includes: [common.yaml]
introduction:
  title: 観測所
  text: 観測所の食堂で目を覚ました。
  premises: 観測所には食堂と機関室がある。
spots:
  hall:
    name: 食堂
    description: 観測所の食堂。
    atmosphere: {{ lighting: bright }}
    objects:
      vent:
        name: 通気口
        description: 床の通気口。
        interactions:
          use_vent:
            display_label: 通気口に潜る
            precondition: {{ all_of: [], failure_text: 入れなかった。 }}
            success_text: 通気口を這って、機関室の通気口から出た。
            perceived_as:
              witness: {{ clear: "{{actor}}が通気口に潜り込んだ。" }}
              sound: null
            effect:
              teleport: {{ who: actor, to: machine_room{seen_arriving} }}
      bell:
        name: 招集の鐘
        description: 壁の鐘。
        interactions:
          ring:
            display_label: 鐘を鳴らす
            precondition: {{ all_of: [], failure_text: 鳴らなかった。 }}
            success_text: 鐘を鳴らした。
            perceived_as:
              witness: {{ clear: "{{actor}}が鐘を鳴らした。" }}
              sound: null
            effect:
              for_everyone:
                people: {{ where: {{ is_at_spot: {{ who: each_person, spot: hall }} }} }}
                effect:
                  teleport: {{ who: each_person, to: machine_room{seen_arriving} }}
  machine_room:
    name: 機関室
    description: 観測所の機関室。
    atmosphere: {{ lighting: {machine_room_lighting} }}
passages:
  corridor: {{ name: 廊下, description: 食堂と機関室をつなぐ廊下。, ends: [hall, machine_room], travel_ticks: 2 }}
characters:
  haru:
    appearance: 年かさの男
    spawn_spot: hall
    known_facts: 観測所の当番。
    objective: 観測所を見回る。
    being: {{ name: ハル }}
  sora:
    appearance: 背の高い若い男
    spawn_spot: hall
    known_facts: 観測所の当番。
    objective: 観測所を見回る。
    being: {{ name: ソラ }}
  mio:
    appearance: 小柄な若い女
    spawn_spot: machine_room
    known_facts: 観測所の当番。
    objective: 観測所を見回る。
    being: {{ name: ミオ }}
outcomes:
  done: {{ announcement: "{{each_person}}は見回りを終えた。" }}
ending:
  ends_when: all_outcomes_decided
time:
  day_night: null
  weather: null
"""


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def templates_of(self, person: PersonId) -> list[str]:
        return [_template(observation) for observation in self.by_person.get(person, [])]

    def actors_of(self, person: PersonId) -> list[PersonId]:
        return [_ACTOR_BY_APPEARANCE[_actor_appearance(observation)] for observation in self.by_person.get(person, [])]


_ACTOR_BY_APPEARANCE = {"年かさの男": _HARU, "背の高い若い男": _SORA}


def _actor_appearance(observation: Observation) -> str:
    assert isinstance(observation.body, TextWithPeople)
    return observation.body.people["actor"].appearance


def _template(observation: Observation) -> str:
    assert isinstance(observation.body, TextWithPeople)
    return observation.body.template


class _Observatory:
    """食堂にハルとソラ、廊下でつながる機関室にミオがいる。食堂には機関室へ抜ける通気口と、食堂の全員を機関室へ集める鐘がある。"""

    def __init__(self, tmp_path: Path, machine_room_lighting: str, seen_arriving: str) -> None:
        shutil.copy(_COMMON, tmp_path / "common.yaml")
        path = tmp_path / "observatory.yaml"
        path.write_text(_observatory(machine_room_lighting, seen_arriving), encoding="utf-8")
        design = load_scenario(path).design
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="observatory",
            scenario_hash="observatory",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.observations = _Observations()
        self._reports = PerceptionReportsReceived()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(self.scope, design, DeliverPerception(self.scope, exit, self._reports))
        )
        self.scope.run(
            lambda session: [
                session.people_register().name(person, DisplayName(person.value)) for person in (_HARU, _MIO, _SORA)
            ]
        )
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def does(self, person: PersonId, tool_name: str, **arguments: str) -> None:
        reply = self._take(
            TakeChosenActionCommand(person, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments))
        )
        assert isinstance(reply, ActionDone), reply

    def falls(self, person: PersonId) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(1000), session.clock().now(), WorldHappening(), happened=UNWATCHED)
            )
        )

    def arrivals_seen_in_machine_room(self) -> int:
        return sum(
            1
            for report in self._reports.reports
            for result in report.stimuli
            if result.stimulus.where == SpotId("machine_room") and result.stimulus.text == _CRAWLED_OUT
        )

    def crawls_through_the_vent(self, person: PersonId) -> None:
        self.does(person, "interact", target="通気口", how="通気口に潜る")

    def rings_the_bell(self, person: PersonId) -> None:
        self.does(person, "interact", target="招集の鐘", how="鐘を鳴らす")


class TestSeenArrivingByVent:
    """通気口で機関室へ瞬間移動したハルが、機関室にいたミオに、明るさに応じて見え、書いた音が聞こえることを保証する。"""

    def test_bright_destination_shows_who_came_out(self, tmp_path: Path) -> None:
        """明るい機関室にいたミオには、ハルが通気口から這い出してきたことが、誰か分かる文で届く。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_CRAWLED_OUT]
        assert observatory.observations.actors_of(_MIO) == [_HARU]

    def test_dark_destination_shows_only_a_shape(self, tmp_path: Path) -> None:
        """暗い機関室にいたミオには、誰か分からない人影の文 (dim) が届く。"""
        observatory = _Observatory(tmp_path, "dark", _SEEN_ONLY)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_SOMETHING_CRAWLED_OUT]

    def test_pitch_dark_destination_shows_nothing(self, tmp_path: Path) -> None:
        """真っ暗な機関室にいたミオには、音を書いていなければ何も届かない。"""
        observatory = _Observatory(tmp_path, "pitch_dark", _SEEN_ONLY)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == []

    def test_written_sound_is_heard_even_in_pitch_dark(self, tmp_path: Path) -> None:
        """音を書くと、真っ暗な機関室にいたミオにも、見えないまま金属の擦れる音だけが届く。"""
        observatory = _Observatory(tmp_path, "pitch_dark", _SEEN_AND_HEARD)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_METAL_SCRAPED]

    def test_sound_is_not_added_to_what_was_seen(self, tmp_path: Path) -> None:
        """音を書いても、明るい機関室で這い出してきたのを見たミオには、同じことを伝える音を別に重ねない (D2268-20)。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_AND_HEARD)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_CRAWLED_OUT]

    def test_the_one_who_arrived_is_not_told_how_they_looked(self, tmp_path: Path) -> None:
        """通気口を抜けたハル本人には、這い出してきた文も音も届かず、成功の文で着いたことを知る。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_AND_HEARD)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_HARU) == []

    def test_unwritten_seen_arriving_tells_the_destination_nothing(self, tmp_path: Path) -> None:
        """seen_arriving を書かなければ、明るい機関室にいたミオには何も届かない。"""
        observatory = _Observatory(tmp_path, "bright", _NOT_WRITTEN)

        observatory.crawls_through_the_vent(_HARU)

        assert observatory.observations.templates_of(_MIO) == []


class TestSeenArrivingForEveryone:
    """for_everyone で食堂の全員を機関室へ瞬間移動させたとき、書いた見え方が、着いた人 1 人ごとに、ほかの知覚と重なっても届くことを保証する (D2487)。"""

    def test_each_arrival_is_its_own_sight(self, tmp_path: Path) -> None:
        """鐘で食堂のハルとソラを明るい機関室へ移すと、二人それぞれの着いたところが、機関室の見える刺激として 1 つずつできる。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)

        observatory.rings_the_bell(_HARU)

        assert observatory.arrivals_seen_in_machine_room() == 2

    def test_one_already_there_is_told_every_arrival(self, tmp_path: Path) -> None:
        """機関室にいたミオには、鐘を鳴らす 1 つの行為から出た知覚でも、ハルとソラの二人分の這い出してきた文が届く。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_CRAWLED_OUT, _CRAWLED_OUT]
        assert observatory.observations.actors_of(_MIO) == [_HARU, _SORA]

    def test_one_who_saw_the_bell_is_told_the_bell_and_the_other_arrival(self, tmp_path: Path) -> None:
        """鐘を鳴らすのを見たソラには、鐘の目撃に続けて、一緒に移されたハルの這い出してきた文が届く。ソラ自身の着いたところは届かない。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_SORA) == ["{actor}が鐘を鳴らした。", _CRAWLED_OUT]
        assert observatory.observations.actors_of(_SORA) == [_HARU, _HARU]

    def test_bell_ringer_sees_the_other_one_moved(self, tmp_path: Path) -> None:
        """鐘を鳴らしたハルには、自分の着いたところは届かず、一緒に機関室へ移されたソラが這い出してきた文が届く。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_HARU) == [_CRAWLED_OUT]
        assert observatory.observations.actors_of(_HARU) == [_SORA]

    def test_sound_is_not_added_to_the_arrivals_seen(self, tmp_path: Path) -> None:
        """音も書いて鐘で二人を明るい機関室へ移すと、ミオには二人分の這い出してきた文だけが届き、同じ着いたところの音は重ならない。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_AND_HEARD)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_CRAWLED_OUT, _CRAWLED_OUT]

    def test_only_one_sound_is_heard_in_pitch_dark(self, tmp_path: Path) -> None:
        """真っ暗な機関室へ鐘で二人を移すと、ミオには見えずに音だけが 1 つ届く。音では何人来たかは分からない。"""
        observatory = _Observatory(tmp_path, "pitch_dark", _SEEN_AND_HEARD)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_MIO) == [_METAL_SCRAPED]

    def test_one_who_saw_the_bell_hears_no_arrival_in_pitch_dark(self, tmp_path: Path) -> None:
        """真っ暗な機関室へ鐘で二人を移すと、鐘を鳴らすのを見たソラには鐘の目撃だけが届き、着いたところの音は届かない。音は印を持たず、同じまとまりの鐘の目撃で埋まるため。"""
        observatory = _Observatory(tmp_path, "pitch_dark", _SEEN_AND_HEARD)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_SORA) == ["{actor}が鐘を鳴らした。"]

    def test_unwritten_seen_arriving_tells_no_one(self, tmp_path: Path) -> None:
        """seen_arriving を書かなければ、鐘で二人を移しても、機関室にいたミオには何も届かない。"""
        observatory = _Observatory(tmp_path, "bright", _NOT_WRITTEN)

        observatory.rings_the_bell(_HARU)

        assert observatory.observations.templates_of(_MIO) == []


class TestSeenArrivingOfABody:
    """倒れた人の体を瞬間移動させても、本人が動いて出てくる見え方は届かないことを保証する (D2487)。"""

    def test_fallen_body_moved_by_the_bell_is_not_seen_crawling_out(self, tmp_path: Path) -> None:
        """食堂で倒れているハルの体を、ソラが鳴らした鐘で機関室へ移しても、ミオにはソラの這い出してきた文だけが届き、ソラにはハルの分が届かない。"""
        observatory = _Observatory(tmp_path, "bright", _SEEN_ONLY)
        observatory.falls(_HARU)
        # 倒れたことはそばのソラに届くので (#2547)、鐘で移したあとに届いたものだけを見る
        observatory.observations.by_person.clear()

        observatory.rings_the_bell(_SORA)

        assert observatory.arrivals_seen_in_machine_room() == 1
        assert observatory.observations.actors_of(_MIO) == [_SORA]
        assert observatory.observations.templates_of(_SORA) == []
