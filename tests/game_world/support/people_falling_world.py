from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
    WorldTimePassed,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.world_time_conditions import TickAtLeastCondition
from ai_rpg_world.game_world.domain.declaration.spot.spot_declaration import SpotDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.ending_declaration import EndingDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.happening_declaration import HappeningDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.joint_action_declaration import JointActionDeclaration
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDeliveryResult
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, PersonId, Ticks, WorldId, WorldTick
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.death_for_tests import die_with_the_world_caught_up
from tests.game_world.support.joint_actions_for_tests import levers_at, pushing
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import (
    character,
    clock_wording,
    compose_world,
    half_hour_ticks_from_midnight,
    nouns,
    spot,
)
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_WORLD = WorldId("people_falling_world")
HARU, SAYO, GEN, NATSU, AKI, FUYU, MIO, KAI = (
    PersonId(name) for name in ("haru", "sayo", "gen", "natsu", "aki", "fuyu", "mio", "kai")
)

LEVERS = levers_at("square")


def _spot_lit(name: str, lighting: Lighting) -> SpotDeclaration:
    declared = spot(name)
    return replace(declared, atmosphere=replace(declared.atmosphere, lighting=lighting))


class ObservationsByPerson:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def bodies_of(self, person: PersonId) -> list[TextWithPeople]:
        bodies = []
        for observation in self.by_person.get(person, []):
            assert isinstance(observation.body, TextWithPeople)
            bodies.append(observation.body)
        return bodies

    def templates_of(self, person: PersonId) -> list[str]:
        return [body.template for body in self.bodies_of(person)]


class WorldOfEightPeople:
    """明るい広場にハル・サヨ・ナツと 2 本のレバー、明るい広間にゲン、暗い穴蔵にアキとフユ、真っ暗な縦穴にミオとカイがいる。猶予は 2 巡り。

    確定したイベントを、刺激に変えて人に届ける受け手 (DeliverPerceptionOfCommittedEvents) が配線されている。
    """

    def __init__(
        self,
        *,
        departed_persons_act: bool = False,
        happenings: Iterable[HappeningDeclaration] = (),
        joint_actions: Iterable[JointActionDeclaration] = (),
    ) -> None:
        self.design = compose_world(
            nouns(
                spots=[
                    spot("square"),
                    spot("hall"),
                    _spot_lit("cellar", Lighting.DARK),
                    _spot_lit("shaft", Lighting.PITCH_DARK),
                ],
                characters=[
                    character("haru", "square"),
                    character("sayo", "square"),
                    character("natsu", "square"),
                    character("gen", "hall"),
                    character("aki", "cellar"),
                    character("fuyu", "cellar"),
                    character("mio", "shaft"),
                    character("kai", "shaft"),
                ],
                objects=LEVERS,
            ),
            object_interactions=pushing(LEVERS),
            happenings=happenings,
            joint_actions=joint_actions,
            ending=EndingDeclaration(ends_when=TickAtLeastCondition(tick=WorldTick(40), failure_text=NoText())),
            world_rules=replace(
                world_rules_for_tests(),
                death=DeathRule(grace=Ticks(2)),
                departed_persons_act=departed_persons_act,
            ),
        )
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="people_falling_world",
            scenario_hash="people_falling_world",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(self.store, distributor)
        self.observations = ObservationsByPerson()
        self.reports = PerceptionReportsReceived()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, self.design, DeliverPerception(self.scope, exit, self.reports)
            )
        )
        self.scope.run(self._name_everyone)

    @staticmethod
    def _name_everyone(session: WorldSession) -> None:
        for person in (HARU, SAYO, GEN, NATSU, AKI, FUYU, MIO, KAI):
            session.people_register().name(person, DisplayName(person.value))

    def faints(self, person: PersonId) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates().vitals(person).take_damage(Damage(999), session.facts().now(), WorldHappening())
            )
        )

    def dies_at_once(self, person: PersonId) -> None:
        self.scope.run(lambda session: die_with_the_world_caught_up(session, person))

    def passes_ticks(self, count: int) -> None:
        for _ in range(count):
            assert isinstance(
                AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand()), WorldTimePassed
            )

    def report_of(self, *texts: str) -> StimulusDeliveryResult:
        (found,) = [
            result for report in self.reports.reports for result in report.stimuli if result.stimulus.text in texts
        ]
        return found
