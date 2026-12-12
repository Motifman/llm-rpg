"""人が同じ場所の獣に打ちかかれること (【選べる操作】に出る、選ぶと痛手を与える、見ていた人に届く) を、廃坑の山村 v2 に獣を足した世界で保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.being.application.action_tools import ActionTools
from ai_rpg_world.being.contract import AgentMove, Observation, OfferedBeingTools, TextWithPeople
from ai_rpg_world.being.contract.text_with_people import PersonPlaceholderValue, UnidentifiedPerson
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.action.attack_monster import AttackMonster, AttackMonsterCommand
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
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
from ai_rpg_world.game_world.domain.action.action_refusal import WorldStateRefusal
from ai_rpg_world.game_world.domain.action.built_in_attempts import AttackMonsterAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotTogether
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterAlreadyDeadException
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    HitPoints,
    MonsterId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import mine_with_beasts
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_FIRST_BEAST = MonsterId("tunnel_beasts_1")
_ATTACK_FIRST = {"target": "坑道の獣 (1)", "how": "打ちかかる"}


@pytest.fixture(scope="module")
def design(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    return mine_with_beasts(tmp_path_factory.mktemp("scenarios"))


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def texts_of(self, person: PersonId) -> list[str]:
        return [_text(observation) for observation in self.by_person.get(person, [])]


def _text(observation: Observation) -> str:
    return _plain(observation.body)


def _plain(text: str | TextWithPeople) -> str:
    if not isinstance(text, TextWithPeople):
        return text
    return text.template.format(**{key: _name_for(person) for key, person in text.people.items()})


def _name_for(person: PersonPlaceholderValue) -> str:
    if isinstance(person, UnidentifiedPerson):
        return "誰か"
    return person.visible_name or person.appearance


class _Tunnel:
    """ゲンとサヨが、坑道の獣 (1)・(2) の眠る薄暗い北の坑道にいる。"""

    def __init__(
        self, design: WorldDesign, spot: SpotId = SpotId("north_tunnel"), sayo_at: SpotId | None = None
    ) -> None:
        self.design = design
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="mine",
            scenario_hash="mine",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

        def move_there(session: WorldSession) -> None:
            for person, name, there in ((_GEN, "ゲン", spot), (_SAYO, "サヨ", sayo_at or spot)):
                session.people_register().name(person, DisplayName(name))
                session.aggregates().whereabouts().teleport(
                    PersonBody(person), design.nouns.spot_of(there), WorldTick(0)
                )

        self.scope.run(move_there)
        self.observations.by_person.clear()

    def choices_table_of_gen(self) -> list[str]:
        choices = OfferActionChoices(self.scope, self.design)(OfferActionChoicesCommand(_GEN))
        table = ActionTools(choices, OfferedBeingTools(inner_thought="inner_thought"), _name_for, recall_limit=3)
        described = table.candidate_table()
        assert described is not None and isinstance(described.text, str)
        return described.text.splitlines()

    def gen_chooses(self, arguments: dict[str, str]) -> object:
        move = AgentMove(call_id="call", tool_name="interact", arguments=arguments)
        return self._take(TakeChosenActionCommand(_GEN, move))

    def gen_attacks_directly(self, monster: MonsterId, called: str) -> object:
        attempt = AttackMonsterAttempt(_GEN, monster, DisplayName(called))
        return AttackMonster(CarryOutAction(self.scope, self.design))(AttackMonsterCommand(attempt))

    def scene_lines_of_sayo(self) -> list[str]:
        here = DescribeScene(self.scope, self.design)(DescribeSceneCommand(_SAYO)).here
        assert here is not None
        return _plain(here.text).splitlines()

    def hp_of(self, monster: MonsterId) -> HitPoints:
        return self.scope.run(lambda session: session.facts().monster(monster).health())


def test_beasts_in_the_tunnel_are_listed_to_be_attacked(design: WorldDesign) -> None:
    """北の坑道にいるゲンの【選べる操作】に、坑道の獣 (1)・(2) が「打ちかかる」の相手として並ぶ。"""
    lines = _Tunnel(design).choices_table_of_gen()

    assert '"坑道の獣 (1)": "打ちかかる"' in lines
    assert '"坑道の獣 (2)": "打ちかかる"' in lines


def test_attacking_takes_away_the_person_attack_damage(design: WorldDesign) -> None:
    """ゲンが坑道の獣 (1) に打ちかかると、獣の HP は 60 から WorldRules.person_attack_damage の 10 だけ減って 50 になり、(2) は減らない。"""
    tunnel = _Tunnel(design)

    reply = tunnel.gen_chooses(_ATTACK_FIRST)

    assert isinstance(reply, ActionDone)
    assert (tunnel.hp_of(_FIRST_BEAST), tunnel.hp_of(MonsterId("tunnel_beasts_2"))) == (
        HitPoints(50, 60),
        HitPoints(60, 60),
    )


def test_sixth_blow_kills_the_beast_without_waiting_between_blows(design: WorldDesign) -> None:
    """打ちかかっても行っているあいだが残らず、同じ tick のうちに続けて打てて、6 回目で HP 60 の獣が 0 になる。"""
    tunnel = _Tunnel(design)

    replies = [tunnel.gen_chooses(_ATTACK_FIRST) for _ in range(6)]

    assert all(isinstance(reply, ActionDone) for reply in replies)
    assert tunnel.hp_of(_FIRST_BEAST) == HitPoints(0, 60)


def test_dead_beast_is_no_longer_offered_and_choosing_it_lists_what_can_be_chosen(design: WorldDesign) -> None:
    """死んだ坑道の獣 (1) は【選べる操作】から消え、それでも選ぶと「選べなかった」と、相手に選べる候補を並べて断る (D2408 の形)。"""
    tunnel = _Tunnel(design)
    for _ in range(6):
        tunnel.gen_chooses(_ATTACK_FIRST)

    lines = tunnel.choices_table_of_gen()
    refused = tunnel.gen_chooses(_ATTACK_FIRST)

    assert not any("坑道の獣 (1)" in line for line in lines)
    assert isinstance(refused, TurnGuidance)
    assert _plain(refused.text).startswith("「坑道の獣 (1)」は選べなかった。「相手」(物も人も)に選べるのは")
    assert "「坑道の獣 (2)」" in _plain(refused.text)


def test_sayo_sees_gen_attack_the_beast(design: WorldDesign) -> None:
    """ゲンが打ちかかると、そばにいたサヨに「ゲンが坑道の獣 (1)に打ちかかった。」が届く。"""
    tunnel = _Tunnel(design)

    tunnel.gen_chooses(_ATTACK_FIRST)

    assert tunnel.observations.texts_of(_SAYO) == ["ゲンが坑道の獣 (1)に打ちかかった。"]


def test_sayo_in_the_next_room_hears_the_blow(design: WorldDesign) -> None:
    """隣の坑夫の詰所にいるサヨには、打ちかかった姿ではなく「何かを打ちつける鈍い音がした。」が聞こえる。"""
    tunnel = _Tunnel(design, sayo_at=SpotId("miners_rest"))

    tunnel.gen_chooses(_ATTACK_FIRST)

    assert tunnel.observations.texts_of(_SAYO) == ["何かを打ちつける鈍い音がした。"]


def test_sayo_sees_the_beast_wounded_after_two_blows(design: WorldDesign) -> None:
    """ゲンが 2 回打ちかかって獣の HP が 40 (7 割未満) になると、サヨの場面の坑道の獣 (1) が「健康、眠っている」から「傷を負っている、こちらを睨んでいる」に変わる。"""
    tunnel = _Tunnel(design)
    before = tunnel.scene_lines_of_sayo()

    tunnel.gen_chooses(_ATTACK_FIRST)
    tunnel.gen_chooses(_ATTACK_FIRST)

    assert '  - "坑道の獣 (1)" (健康、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。' in before
    assert (
        '  - "坑道の獣 (1)" (傷を負っている、こちらを睨んでいる) — 坑道の闇に棲みついた、熊ほどの大きさの獣。'
        in tunnel.scene_lines_of_sayo()
    )


def test_beast_in_the_dark_cannot_be_attacked_by_name(design: WorldDesign) -> None:
    """灯りの無いゲンには、暗い乗り場の獣が「暗がりに何かがいる」としか見えないので、打ちかかる相手として並ばない。"""
    lines = _Tunnel(design, SpotId("lift_landing")).choices_table_of_gen()

    assert any(line.startswith('"カンテラ"') for line in lines)
    assert not any("打ちかかる" in line for line in lines)


def test_attack_on_a_beast_elsewhere_is_refused_as_not_together(design: WorldDesign) -> None:
    """乗り場にいる坑道の獣 (3) に北の坑道から打ちかかる試みは、一緒にいないとして断られ、獣の HP は減らない。"""
    tunnel = _Tunnel(design)
    landing_beast = MonsterId("landing_beast_1")

    reply = tunnel.gen_attacks_directly(landing_beast, "坑道の獣 (3)")

    assert isinstance(reply, ActionRefused)
    assert reply.refusal.reason == NotTogether()
    assert tunnel.hp_of(landing_beast) == HitPoints(60, 60)


def test_attack_on_a_beast_already_dead_is_refused_by_the_world(design: WorldDesign) -> None:
    """選べる行動を作ったあとに獣が死んでいた場合の試みは、世界の状態の断り (MonsterAlreadyDeadException) になり、例外で止まらない。"""
    tunnel = _Tunnel(design)
    for _ in range(6):
        tunnel.gen_chooses(_ATTACK_FIRST)

    reply = tunnel.gen_attacks_directly(_FIRST_BEAST, "坑道の獣 (1)")

    assert isinstance(reply, ActionRefused)
    assert reply.refusal.reason == WorldStateRefusal(RefusalCode(MonsterAlreadyDeadException.error_code))
    assert reply.refusal.text.template.template == "それはもう息絶えていた。"
