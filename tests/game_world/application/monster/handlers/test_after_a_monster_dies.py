"""獣が死んだとき (MonsterDiedEvent)、湧きの帳簿に倒した記録を書き、落とす物を地面に置き、見ていた人に死んだ文を届け、「倒されたら」の条件が真になることを、廃坑の山村 v2 に獣を足した世界で保証する。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, Observation, TextWithPeople
from ai_rpg_world.being.contract.text_with_people import PersonPlaceholderValue, UnidentifiedPerson
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.monster.drop_monster_loot import DropMonsterLoot
from ai_rpg_world.game_world.application.monster.handlers.drop_monster_loot_handler import DropMonsterLootHandler
from ai_rpg_world.game_world.application.monster.handlers.note_monster_kill_handler import NoteMonsterKillHandler
from ai_rpg_world.game_world.application.monster.note_monster_kill import NoteMonsterKill
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.monster_conditions import MonsterKilledCondition
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.monster import MonsterDiedEvent
from ai_rpg_world.game_world.domain.monster.monster_spawn_records import MonsterKill
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    MonsterId,
    MonsterSpawnId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import BEASTS, mine_with_beasts
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_TUNNEL = SpotId("north_tunnel")
_ATTACK_FIRST = {"target": "坑道の獣 (1)", "how": "打ちかかる"}
_TUNNEL_BEASTS = MonsterSpawnId("tunnel_beasts")
_DROPS_TWO_OILS = BEASTS.replace(
    "    gives_up_after: 4\n", "    gives_up_after: 4\n    drops: [{ item_spec: lamp_oil, count: 2 }]\n", 1
)
_DROPS_NOTHING_BY_CHANCE = BEASTS.replace(
    "    gives_up_after: 4\n", "    gives_up_after: 4\n    drops: [{ item_spec: lamp_oil, count: 2, chance: 0 }]\n", 1
)
_DROPS_TWO_KINDS_OF_THINGS = BEASTS.replace(
    "    gives_up_after: 4\n",
    "    gives_up_after: 4\n    drops: [{ item_spec: lamp_oil, count: 3, chance: 0.5 }, { item_spec: lamp, count: 1, chance: 0.5 }]\n",
    1,
)
_DIES_ITS_OWN_WAY = BEASTS.replace(
    "    gives_up_after: 4\n",
    '    gives_up_after: 4\n    perceptions:\n      died:\n        witness: { clear: "{actor}の一撃で、{monster}は最後に一声吠えて息絶えた。" }\n        sound: null\n',
    1,
)


@pytest.fixture(scope="module")
def design(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    return mine_with_beasts(tmp_path_factory.mktemp("scenarios"))


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def texts_of(self, person: PersonId) -> list[str]:
        return [_plain(observation.body) for observation in self.by_person.get(person, [])]


def _plain(text: str | TextWithPeople) -> str:
    if not isinstance(text, TextWithPeople):
        return text
    return text.template.format(**{key: _name_for(person) for key, person in text.people.items()})


def _name_for(person: PersonPlaceholderValue) -> str:
    if isinstance(person, UnidentifiedPerson):
        return "誰か"
    return person.visible_name or person.appearance


class _CountedDraws(SeedableRandomSource):
    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        self.draws = 0

    def next_fraction(self) -> float:
        self.draws += 1
        return super().next_fraction()


class _Tunnel:
    """ゲンが坑道の獣 (1)・(2) の眠る北の坑道にいて、サヨは同じ坑道か隣の坑夫の詰所にいる。獣が死んだときのハンドラを登録してある。"""

    def __init__(self, design: WorldDesign, sayo_at: SpotId = _TUNNEL, path: Path | str = ":memory:") -> None:
        self.design = design
        self.random = _CountedDraws(0)
        self.store = SqliteWorldStore.create(
            path, world_id=_WORLD, scenario="mine", scenario_hash="mine", design=design, random=self.random
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(self.store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        distributor.register_handler(MonsterDiedEvent, NoteMonsterKillHandler(NoteMonsterKill(self.scope)))
        distributor.register_handler(MonsterDiedEvent, DropMonsterLootHandler(DropMonsterLoot(self.scope, design)))
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

        def move_there(session: WorldSession) -> None:
            for person, name, there in ((_GEN, "ゲン", _TUNNEL), (_SAYO, "サヨ", sayo_at)):
                session.people_register().name(person, DisplayName(name))
                session.aggregates().whereabouts().teleport(
                    PersonBody(person), design.nouns.spot_of(there), WorldTick(0)
                )

        self.scope.run(move_there)
        self.observations.by_person.clear()

    def gen_strikes(self, times: int) -> None:
        for _ in range(times):
            self._take(
                TakeChosenActionCommand(_GEN, AgentMove(call_id="c", tool_name="interact", arguments=_ATTACK_FIRST))
            )

    def killed_condition_holds(self) -> bool:
        condition = MonsterKilledCondition(
            spawn=self.design.nouns.monster_spawn_of(_TUNNEL_BEASTS), failure_text=NoText()
        )
        return self.scope.run(lambda session: condition.holds(session.facts(), WorldTimePassing(WorldTick(0))))

    def draws_of_the_next_strike(self) -> int:
        before = self.random.draws
        self.gen_strikes(1)
        return self.random.draws - before

    def flag_is_raised(self, flag: str) -> bool:
        declared = self.design.nouns.flag(flag, DesignLocation("flag", flag, ""))
        return self.scope.run(lambda session: session.facts().flags().is_raised(declared))

    def kills(self) -> tuple[MonsterKill, ...]:
        return self.scope.run(lambda session: session.aggregates().monster_spawn_records().memento().kills)

    def ground_item_names_in_the_tunnel(self) -> list[str]:
        def names(session: WorldSession) -> list[str]:
            facts = session.facts()
            return [
                self.design.nouns.item_spec_of(facts.item(item).spec_id).name.text
                for item in facts.ground_items(_TUNNEL).items()
            ]

        return self.scope.run(names)


def test_kill_is_noted_in_the_spawn_records_with_who_struck_last(design: WorldDesign) -> None:
    """ゲンの 6 回目の一撃で坑道の獣 (1) が死ぬと、湧きの帳簿に tunnel_beasts_1 を tunnel_beasts の湧きでゲンが倒したと書かれる。"""
    tunnel = _Tunnel(design)

    tunnel.gen_strikes(6)

    assert tunnel.kills() == (
        MonsterKill(monster=MonsterId("tunnel_beasts_1"), spawn=_TUNNEL_BEASTS, killed_by=_GEN, at=WorldTick(0)),
    )


def test_killed_condition_turns_true_only_after_the_beast_dies(design: WorldDesign) -> None:
    """「tunnel_beasts が倒されたら」(MonsterKilledCondition) は、5 回打っただけでは偽で、6 回目で獣が死ぬと真になる。"""
    tunnel = _Tunnel(design)

    tunnel.gen_strikes(5)
    before = tunnel.killed_condition_holds()
    tunnel.gen_strikes(1)

    assert (before, tunnel.killed_condition_holds()) == (False, True)


def test_people_there_see_the_beast_fall(design: WorldDesign) -> None:
    """6 回目の一撃のあと、そばのサヨにも打ったゲンにも、打ちかかった文に続いて「坑道の獣 (1)が地に崩れ落ち、動かなくなった。」が届く。"""
    tunnel = _Tunnel(design)

    tunnel.gen_strikes(6)

    assert tunnel.observations.texts_of(_SAYO)[-2:] == [
        "ゲンが坑道の獣 (1)に打ちかかった。",
        "坑道の獣 (1)が地に崩れ落ち、動かなくなった。",
    ]
    assert tunnel.observations.texts_of(_GEN) == ["坑道の獣 (1)が地に崩れ落ち、動かなくなった。"]


def test_person_next_door_hears_only_the_killing_blow(design: WorldDesign) -> None:
    """隣の坑夫の詰所にいるサヨには、獣が倒れたことは届かず、とどめの一撃の「何かを打ちつける鈍い音がした。」だけが聞こえる (D2420-3)。"""
    tunnel = _Tunnel(design, sayo_at=SpotId("miners_rest"))

    tunnel.gen_strikes(6)

    assert tunnel.observations.texts_of(_SAYO)[-1] == "何かを打ちつける鈍い音がした。"


def test_kind_with_its_own_died_text_is_described_with_it(tmp_path: Path) -> None:
    """種類に perceptions.died を書いた坑道の獣が死ぬと、共通の部品の文ではなく、その種類の文が、{actor} を倒したゲンにしてサヨに届く。"""
    tunnel = _Tunnel(mine_with_beasts(tmp_path, _DIES_ITS_OWN_WAY))

    tunnel.gen_strikes(6)

    assert tunnel.observations.texts_of(_SAYO)[-1] == "ゲンの一撃で、坑道の獣 (1)は最後に一声吠えて息絶えた。"


def test_beast_without_drops_leaves_nothing_on_the_ground(design: WorldDesign) -> None:
    """落とす物の無い坑道の獣が死んでも、北の坑道の地面には何も増えない。"""
    tunnel = _Tunnel(design)

    tunnel.gen_strikes(6)

    assert tunnel.ground_item_names_in_the_tunnel() == []


def test_beast_dropping_two_oils_leaves_them_where_it_died(tmp_path: Path) -> None:
    """カンテラの油を 2 つ (確率を書かず必ず) 落とす種類の獣が死ぬと、死んだ北の坑道の地面にカンテラの油が 2 つ置かれる。"""
    tunnel = _Tunnel(mine_with_beasts(tmp_path, _DROPS_TWO_OILS))

    tunnel.gen_strikes(6)

    assert tunnel.ground_item_names_in_the_tunnel() == ["カンテラの油", "カンテラの油"]


def test_reopened_world_with_beasts_reads_its_spawn_records(design: WorldDesign, tmp_path: Path) -> None:
    """獣のいる世界を保存して開き直すと、湧きの帳簿が読め、倒された記録が残っている。"""
    path = tmp_path / "world.sqlite"
    tunnel = _Tunnel(design, path=path)
    tunnel.gen_strikes(6)
    tunnel.store.close()

    reopened = SqliteWorldStore.open(path, scenario_hash="mine", design=design, random=SeedableRandomSource(0))
    scope = CommandScope(reopened, CommittedEventsDistributor())

    assert scope.run(lambda session: session.facts().monster_spawn_records().was_killed(_TUNNEL_BEASTS))


def test_drop_with_no_chance_leaves_nothing(tmp_path: Path) -> None:
    """落とす確率 0 のカンテラの油は、獣が死んでも地面に置かれない。"""
    tunnel = _Tunnel(mine_with_beasts(tmp_path, _DROPS_NOTHING_BY_CHANCE))

    tunnel.gen_strikes(6)

    assert tunnel.ground_item_names_in_the_tunnel() == []


def test_loot_draws_once_per_drop_and_not_at_all_without_drops(tmp_path: Path, design: WorldDesign) -> None:
    """とどめの一撃は、落とす物の無い坑道の獣ならふつうの一撃とくじを引く回数が同じで、落とす物を 2 つ書いた種類なら (数によらず) 2 回多く引く。"""
    plain, with_drops = _Tunnel(design), _Tunnel(mine_with_beasts(tmp_path, _DROPS_TWO_KINDS_OF_THINGS))
    plain.gen_strikes(4)
    with_drops.gen_strikes(4)

    ordinary = (plain.draws_of_the_next_strike(), with_drops.draws_of_the_next_strike())
    killing = (plain.draws_of_the_next_strike(), with_drops.draws_of_the_next_strike())

    assert ordinary[0] == ordinary[1]
    assert (killing[0] - ordinary[0], killing[1] - ordinary[1]) == (0, 2)


def test_happening_on_the_kill_fires_on_the_killing_blows_turn(tmp_path: Path) -> None:
    """「tunnel_beasts が倒されたら」旗を上げる出来事は、6 回目の一撃を選んだその手番のうちに起き、5 回目までは起きない。"""
    happening = (
        "  beast_down:\n"
        "    condition: { monster_killed: tunnel_beasts }\n"
        "    once: true\n"
        "    effect: { raise_flag: generator_hum_heard }\n"
    )
    tunnel = _Tunnel(mine_with_beasts(tmp_path, happening=happening))

    tunnel.gen_strikes(5)
    before = tunnel.flag_is_raised("generator_hum_heard")
    tunnel.gen_strikes(1)

    assert (before, tunnel.flag_is_raised("generator_hum_heard")) == (False, True)
