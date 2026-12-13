"""倒れた人が猶予を使い切って死んだとき (PersonDiedEvent)、体のある場所の人に、目撃の規則どおりに死んだ文が届き、死んだ本人には届かないことを、確定したイベントを届ける配線の上で保証する。"""

from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.being.contract.text_with_people import PersonInText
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
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDeliveryResult
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, PersonId, Ticks, WorldId, WorldTick
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.death_for_tests import die_with_the_world_caught_up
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

_WORLD = WorldId("death_seen_world")
_HARU, _SAYO, _GEN, _NATSU, _AKI, _FUYU, _MIO, _KAI = (
    PersonId(name) for name in ("haru", "sayo", "gen", "natsu", "aki", "fuyu", "mio", "kai")
)
_DIED = "倒れていた{actor}が、息を引き取った。"
_DIED_IN_THE_DARK = "暗がりで、倒れていた人影が息をしなくなった。"


def _spot_lit(name: str, lighting: Lighting) -> SpotDeclaration:
    declared = spot(name)
    return replace(declared, atmosphere=replace(declared.atmosphere, lighting=lighting))


class _Observations:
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


class _World:
    """明るい広場にハル・サヨ・ナツ、明るい広間にゲン、暗い穴蔵にアキとフユ、真っ暗な縦穴にミオとカイがいる。猶予は 2 巡り。

    確定したイベントを、刺激に変えて人に届ける受け手 (DeliverPerceptionOfCommittedEvents) が配線されている。
    """

    def __init__(self, *, departed_persons_act: bool = False) -> None:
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
            ),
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
            scenario="death_seen_world",
            scenario_hash="death_seen_world",
            design=self.design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=self.design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(self.store, distributor)
        self.observations = _Observations()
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
        for person in (_HARU, _SAYO, _GEN, _NATSU, _AKI, _FUYU, _MIO, _KAI):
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

    def report_of_the_death(self) -> StimulusDeliveryResult:
        (died,) = [
            result
            for report in self.reports.reports
            for result in report.stimuli
            if result.stimulus.text in (_DIED, _DIED_IN_THE_DARK)
        ]
        return died


class TestSeenInTheSamePlace:
    """死んだ文が、体のある場所で見ていた人にだけ届くことを保証する。"""

    def test_haru_beside_sayo_sees_her_die(self) -> None:
        """広場で倒れたサヨが 2 巡りの猶予を使い切ると、同じ広場のハルに「倒れていた{actor}が、息を引き取った。」が届き、{actor} にはサヨの見た目が入る。"""
        world = _World()
        world.faints(_SAYO)

        world.passes_ticks(2)

        (died,) = [body for body in world.observations.bodies_of(_HARU) if body.template == _DIED]
        assert died.people["actor"] == PersonInText(handle=1, appearance="sayo の見た目", visible_name=None)

    def test_death_is_not_told_before_the_grace_runs_out(self) -> None:
        """猶予が 2 巡りなら、1 巡りたっただけではサヨは倒れたままで、ハルに死んだ文は届かない。"""
        world = _World()
        world.faints(_SAYO)

        world.passes_ticks(1)

        assert _DIED not in world.observations.templates_of(_HARU)

    def test_the_dead_herself_is_not_told(self) -> None:
        """死んだサヨ本人には、自分が死んだ文は届かない。去った人が動かない世界では、死んだ人はもともと受け取る人に入らない (本人に渡さない決まりは TestSeenByTheDeparted が見張る)。"""
        world = _World()
        world.faints(_SAYO)

        world.passes_ticks(2)

        assert _DIED not in world.observations.templates_of(_SAYO)

    def test_gen_in_another_place_is_not_told(self) -> None:
        """隣の広間のゲンには届かず、記録に理由「その場にいない」が残らない (届く見込みが無いので並ばない)。"""
        world = _World()
        world.faints(_SAYO)

        world.passes_ticks(2)

        died = world.report_of_the_death()
        assert _DIED not in world.observations.templates_of(_GEN)
        assert _GEN not in {*died.perceived_by, *died.kept_for, *died.missed_by}

    def test_natsu_fainted_beside_her_neither_sees_nor_keeps_it(self) -> None:
        """同じ広場で気を失っているナツには届かず、起きてから知る文も無いので、ためもしない (記録に「気を失っている」)。"""
        world = _World()
        world.faints(_SAYO)
        world.passes_ticks(1)
        world.faints(_NATSU)

        world.passes_ticks(1)

        died = world.report_of_the_death()
        assert _NATSU not in {*died.perceived_by, *died.kept_for}
        assert died.missed_by[_NATSU] is NotPerceivedReason.UNCONSCIOUS


class TestSeenAsTheLightAllows:
    """死んだ文が、場所の明るさに応じて、名前・人影・見えない、に分かれることを保証する。"""

    def test_in_the_dark_fuyu_sees_only_a_shape(self) -> None:
        """暗い穴蔵でアキが死ぬと、フユには誰か分からない「暗がりで、倒れていた人影が息をしなくなった。」が届く。"""
        world = _World()
        world.faints(_AKI)

        world.passes_ticks(2)

        assert _DIED_IN_THE_DARK in world.observations.templates_of(_FUYU)
        assert _DIED not in world.observations.templates_of(_FUYU)

    def test_in_pitch_dark_kai_beside_her_does_not_see_it(self) -> None:
        """真っ暗な縦穴でミオが死んでも、同じ縦穴のカイには届かず、記録に理由「暗すぎる」が残る。"""
        world = _World()
        world.faints(_MIO)

        world.passes_ticks(2)

        assert world.observations.templates_of(_KAI) == []
        assert world.report_of_the_death().missed_by[_KAI] is NotPerceivedReason.TOO_DARK


class TestSeenByTheDeparted:
    """死んだ人が去った人として残る世界 (departed_persons_act) で、先に死んだ人には見え、死んだ本人には届かないことを保証する。"""

    def test_haru_already_departed_sees_sayo_die(self) -> None:
        """広場で先に死んで去った人になったハルには、サヨが死んだ文が名前で届く。"""
        world = _World(departed_persons_act=True)
        world.dies_at_once(_HARU)
        world.faints(_SAYO)

        world.passes_ticks(2)

        assert _DIED in world.observations.templates_of(_HARU)

    def test_sayo_departing_does_not_see_her_own_death(self) -> None:
        """死んで去った人として同じ広場に置かれるサヨ本人には、自分が死んだ文は届かない。"""
        world = _World(departed_persons_act=True)
        world.faints(_SAYO)

        world.passes_ticks(2)

        assert _DIED not in world.observations.templates_of(_SAYO)
        assert _SAYO not in world.report_of_the_death().perceived_by
