from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import AgentMove, JsonValue, Observation, TextWithPeople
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
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.perception_reports import PerceptionReportsReceived

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_GEN, _HARU, _SAYO = PersonId("gen"), PersonId("haru"), PersonId("sayo")


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _GenAndHaruInTheOffice:
    """廃坑の山村 v2 を開き、互いの名前を知らないゲンとハルと、ゲンを知っているサヨを、明るい鉱山会社の事務所に置く。"""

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
        distributor = CommittedEventsDistributor()
        self._scope = CommandScope(store, distributor)
        self._design = design
        self._observations: list[tuple[PersonId, Observation]] = []
        deliver = DeliverPerception(
            self._scope,
            ObservationExit(_WORLD, design.day_night.declared(), design.clock_wording, self),
            PerceptionReportsReceived(),
        )
        self._scope.run(self._move_to_office)
        distributor.register_receiver(DeliverPerceptionOfCommittedEvents(self._scope, design, deliver))
        self._take = TakeChosenAction(self._scope, design, SettleWorldConditions(self._scope, design))

    def receive(self, person: PersonId, observation: Observation) -> None:
        self._observations.append((person, observation))

    def _move_to_office(self, session: WorldSession) -> None:
        office = self._design.nouns.spot_of(SpotId("company_office"))
        for person, name in ((_GEN, "ゲン"), (_HARU, "ハル"), (PersonId("mio"), "ミオ"), (PersonId("sayo"), "サヨ")):
            session.people_register().name(person, DisplayName(name))
        for person in (_GEN, _HARU, _SAYO):
            session.aggregates().whereabouts().teleport(PersonBody(person), office, WorldTick(0))

    def gen_chooses(self, tool_name: str, **arguments: JsonValue) -> None:
        self.chooses(_GEN, tool_name, **arguments)

    def chooses(self, person: PersonId, tool_name: str, **arguments: JsonValue) -> None:
        self._take(TakeChosenActionCommand(person, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments)))

    def handle_of(self, person: PersonId) -> int:
        return self._scope.run(lambda session: session.facts().people_register().handle_of(person).value)

    def what_haru_reads(self) -> list[str]:
        return [
            text_naming_people(observation.body)
            for person, observation in self._observations
            if person == _HARU and isinstance(observation.body, TextWithPeople)
        ]


class TestIntroductionHeardInMineVillage:
    """廃坑の山村 v2 で、名前を知らない相手の名乗りを聞いた人が、名乗り・名前を知ったこと・その後の名前の順に読むことを保証する (#2384)。"""

    def test_haru_reads_the_introduction_then_learns_and_then_sees_gens_name(self, mine_village: WorldDesign) -> None:
        """ゲンが「よろしく頼む」と名乗ってから「金庫はこっちだ」と話すと、ハルは見た目の名乗り、「…は、ゲンというらしい。」、名前の発言の順に読む。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.gen_chooses("introduce_self", say_inline="よろしく頼む")
        office.gen_chooses("speak", reach="ふつうの声で話す", content="金庫はこっちだ")

        assert office.what_haru_reads() == [
            "煤けた坑夫の上着を着た初老の男が「よろしく頼む」と名乗った。",
            "煤けた坑夫の上着を着た初老の男は、ゲンというらしい。",
            "ゲンが「金庫はこっちだ」と言った。",
        ]

    def test_haru_learns_gens_name_when_sayo_calls_him_by_it(self, mine_village: WorldDesign) -> None:
        """サヨがゲンに向かって「ゲン、こっちです」と言うと、ハルは「…に向かって」の発言のすぐ後に「…は、ゲンというらしい。」を読む。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.chooses(
            _SAYO,
            "speak",
            reach="ふつうの声で話す",
            to={"person": office.handle_of(_GEN)},
            content="ゲン、こっちです",
        )

        assert office.what_haru_reads() == [
            "綿入れを着込んだ若い娘が煤けた坑夫の上着を着た初老の男に向かって「ゲン、こっちです」と言った。",
            "煤けた坑夫の上着を着た初老の男は、ゲンというらしい。",
        ]

    def test_name_whispered_to_gen_tells_haru_nothing(self, mine_village: WorldDesign) -> None:
        """サヨがゲンに「ゲン、こっちです」とささやいても、ハルにはささやいたことしか分からず、ゲンの名前を知ったことの観測は無い。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.chooses(
            _SAYO,
            "speak",
            reach="ささやく",
            to={"person": office.handle_of(_GEN)},
            content="ゲン、こっちです",
        )

        assert not any("というらしい" in line for line in office.what_haru_reads())
        assert office.what_haru_reads() != []


class TestOwnNameSpokenInMineVillage:
    """廃坑の山村 v2 で、話の中で自分の名前を言った人の名前を、同じ場所で聞いた人が名乗りと同じく知ることを保証する (#2437)。"""

    def test_haru_learns_gens_name_when_gen_says_it_while_speaking(self, mine_village: WorldDesign) -> None:
        """ゲンが「わしはゲン、この村の坑夫だ」と話してから「金庫はこっちだ」と話すと、ハルは見た目の発言、「…は、ゲンというらしい。」、名前の発言の順に読む。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.gen_chooses("speak", reach="ふつうの声で話す", content="わしはゲン、この村の坑夫だ")
        office.gen_chooses("speak", reach="ふつうの声で話す", content="金庫はこっちだ")

        assert office.what_haru_reads() == [
            "煤けた坑夫の上着を着た初老の男が「わしはゲン、この村の坑夫だ」と言った。",
            "煤けた坑夫の上着を着た初老の男は、ゲンというらしい。",
            "ゲンが「金庫はこっちだ」と言った。",
        ]

    def test_haru_learns_gens_name_from_words_added_to_waiting(self, mine_village: WorldDesign) -> None:
        """ゲンが待つ行動に一言「ゲンだ、よろしく」を添えると、ハルはその一言のすぐ後に「…は、ゲンというらしい。」を読み、続く待つ姿は名前で読む。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.gen_chooses("wait", say_inline="ゲンだ、よろしく")

        assert office.what_haru_reads() == [
            "煤けた坑夫の上着を着た初老の男が「ゲンだ、よろしく」と言った。",
            "煤けた坑夫の上着を着た初老の男は、ゲンというらしい。",
            "ゲンはじっとしている。",
        ]

    def test_gen_naming_someone_else_tells_haru_no_name(self, mine_village: WorldDesign) -> None:
        """ゲンが相手を決めずに「サヨは金庫の鍵を持っている」と言っても、ハルはゲンの名前もサヨの名前も知らない。"""
        office = _GenAndHaruInTheOffice(mine_village)

        office.gen_chooses("speak", reach="ふつうの声で話す", content="サヨは金庫の鍵を持っている")

        assert office.what_haru_reads() == ["煤けた坑夫の上着を着た初老の男が「サヨは金庫の鍵を持っている」と言った。"]
