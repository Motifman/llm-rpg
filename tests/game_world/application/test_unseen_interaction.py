"""操作の perceived_as.witness に unseen と書いた操作が、ほかの人に操作したところを見せず、本人の文・音・知らせ・効果の知らせは今どおり届けることを保証する (#2486)。"""

from __future__ import annotations

from pathlib import Path

from ai_rpg_world.being.contract import AgentMove, JsonValue, Observation, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import (
    SettleWorldConditions,
    SettleWorldConditionsCommand,
)
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.control_room_scenario import (
    CUT_POWER_SOUND,
    CUT_POWER_SUCCESS,
    LIGHTS_WENT_OUT,
    SILENT,
    UNSEEN_WITNESS,
    control_room_text,
    write_control_room,
)
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_AYA, _BEN, _CHIE = PersonId("aya"), PersonId("ben"), PersonId("chie")
_SEEN_WITNESS = '          witness: { clear: "{actor}が端末を操作した。" }\n'
_WITH_SOUND = "          sound: { loudness: normal, clear: どこかで低い唸りが止まった。, muffled: どこかで低い唸りが止まった。 }\n"


def _plain(text: str | TextWithPeople) -> str:
    return text.template if isinstance(text, TextWithPeople) else text


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def texts_of(self, person: PersonId) -> list[str]:
        return [_plain(observation.body) for observation in self.by_person.get(person, [])]


class _ControlRoom:
    """管制室にアヤ (携帯端末を持つ) とベン、隣の機関室にチエがいる観測所を、書き換えた知覚の宣言で開く。"""

    def __init__(self, directory: Path, witness: str, sound: str = SILENT) -> None:
        self.design = load_scenario(write_control_room(directory, control_room_text(witness, sound))).design
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="control_room",
            scenario_hash="control_room",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, self.design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        self.scope.run(self._name_everyone)
        settle = SettleWorldConditions(self.scope, self.design)
        settle(SettleWorldConditionsCommand(SettlingOccasion.AFTER_COMMAND))
        self._take = TakeChosenAction(self.scope, self.design, settle)

    def _name_everyone(self, session: WorldSession) -> None:
        for person, name in ((_AYA, "アヤ"), (_BEN, "ベン"), (_CHIE, "チエ")):
            session.people_register().name(person, DisplayName(name))

    def aya_cuts_the_power(self) -> ActionDone | ActionRefused | TurnGuidance:
        move = AgentMove(call_id="call", tool_name="interact", arguments=_CUT_POWER)
        return self._take(TakeChosenActionCommand(_AYA, move))

    def lighting_of(self, spot: str) -> Lighting:
        return self.scope.run(
            lambda session: (
                session.facts().atmospheres().atmosphere_of(self.design.nouns.spot_of(SpotId(spot))).lighting
            )
        )


_CUT_POWER: dict[str, JsonValue] = {"target": "携帯端末", "how": "配電を落とす"}


class TestUnseenInteractionShowsNoOneTheAct:
    """unseen の操作は、同じ場所にいる人にも操作したところを届けず、本人には成功の文を返すことを保証する。"""

    def test_person_in_the_same_room_perceives_nothing_of_the_act(self, tmp_path: Path) -> None:
        """管制室でアヤが音の無い unseen の「配電を落とす」をすると、目の前のベンには操作したところは届かず、効果が起こした出来事の知らせ「機関室の灯りが落ちたらしい。」だけが届く。"""
        room = _ControlRoom(tmp_path, UNSEEN_WITNESS)

        reply = room.aya_cuts_the_power()

        assert isinstance(reply, ActionDone)
        assert room.observations.texts_of(_BEN) == [LIGHTS_WENT_OUT]

    def test_the_same_act_with_witness_texts_is_seen_by_the_person_in_the_room(self, tmp_path: Path) -> None:
        """目撃の文を書いた同じ操作なら、管制室のベンに「アヤが端末を操作した」が出来事の知らせより先に届く (上の試験の対照)。"""
        room = _ControlRoom(tmp_path, _SEEN_WITNESS)

        room.aya_cuts_the_power()

        assert room.observations.texts_of(_BEN) == ["{actor}が端末を操作した。", LIGHTS_WENT_OUT]

    def test_actor_gets_the_success_text(self, tmp_path: Path) -> None:
        """unseen の操作をしたアヤには、成功の文「端末から主配電盤を落とした。」が返る。"""
        room = _ControlRoom(tmp_path, UNSEEN_WITNESS)

        reply = room.aya_cuts_the_power()

        assert isinstance(reply, ActionDone)
        assert isinstance(reply.outcome.noticed, TextAboutPeople)
        assert reply.outcome.noticed.template.template == CUT_POWER_SUCCESS

    def test_effect_of_the_act_takes_place(self, tmp_path: Path) -> None:
        """unseen の操作でも効果は起き、機関室が暗くなる。"""
        room = _ControlRoom(tmp_path, UNSEEN_WITNESS)

        room.aya_cuts_the_power()

        assert room.lighting_of("engine_room") is Lighting.DARK


class TestWhatUnseenInteractionStillTells:
    """unseen は操作したところだけを隠し、書いた音と、効果が起こした出来事の知らせは届けることを保証する。"""

    def test_written_sound_reaches_the_person_in_the_room(self, tmp_path: Path) -> None:
        """unseen の操作に音を書くと、管制室のベンには音と出来事の知らせが届き、操作したところは届かない。"""
        room = _ControlRoom(tmp_path, UNSEEN_WITNESS, _WITH_SOUND)

        room.aya_cuts_the_power()

        assert room.observations.texts_of(_BEN) == [CUT_POWER_SOUND, LIGHTS_WENT_OUT]

    def test_notice_of_what_the_effect_set_off_reaches_everyone(self, tmp_path: Path) -> None:
        """unseen の操作が上げた旗で出来事が起きると、その出来事の知らせ「機関室の灯りが落ちたらしい。」は管制室のベンにも機関室のチエにも届く。"""
        room = _ControlRoom(tmp_path, UNSEEN_WITNESS)

        room.aya_cuts_the_power()

        assert (room.observations.texts_of(_BEN), room.observations.texts_of(_CHIE)) == (
            [LIGHTS_WENT_OUT],
            [LIGHTS_WENT_OUT],
        )
