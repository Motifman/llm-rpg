from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import pytest

from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person import Died, WorldHappening
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    FlagId,
    GroupDecisionId,
    PersonId,
    SpotId,
    WorldStageId,
)
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson
from ai_rpg_world.game_world.domain.world_progress import GroupDecision, VoteFor
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
HARU = PersonId("haru")
MIO = PersonId("mio")
GEN = PersonId("gen")
SAYO = PersonId("sayo")
EVERYONE = frozenset({HARU, MIO, GEN, SAYO})
NORTH_SHAFT_HEAD = SpotId("north_shaft_head")

_FLAGS = """\
  waiting_left: {}
  departing_entered: {}
  rider_chosen: {}
  rider_undecided: {}
"""

_STAGES_AND_VOTE = """
initial_stage: waiting
world_stages:
  waiting:
    allowed_actions: all
    when_entered: { no_effect: null }
    when_left: { raise_flag: waiting_left }
  departing:
    allowed_actions: all
    when_entered: { raise_flag: departing_entered }
    when_left: { no_effect: null }
group_decisions:
  rider:
    name: 籠に乗る人
    abstain_allowed: false
    reveals_ballots: false
    voters: { where: { all_of: [] } }
    choices: { where: { all_of: [] } }
    when_started: { announcement: 籠に乗る人を決める投票が始まった。 }
    when_decided: { announcement: "籠に乗る人は{chosen}に決まった。", effect: { raise_flag: rider_chosen } }
    when_undecided: { announcement: 籠に乗る人は決まらなかった。, effect: { raise_flag: rider_undecided } }
"""

_Answer = TypeVar("_Answer")


def _mine_with_stages_and_vote(root: Path) -> Path:
    """廃坑の山村 v2 に、去った人が動く決まりと、待つ・発つの 2 段階と、全員が全員から選ぶ「籠に乗る人」の投票を足した世界。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    scenario = root / "mine_with_stages_and_vote.yaml"
    mine = (
        (_SCENARIOS / "mine_village_v2.yaml")
        .read_text(encoding="utf-8")
        .replace("rules:\n", "rules:\n  departed_persons_act: true\n  death: { grace: 1 }\n", 1)
        .replace("flags:\n", "flags:\n" + _FLAGS, 1)
    )
    scenario.write_text(mine + _STAGES_AND_VOTE, encoding="utf-8")
    return scenario


def _started_play(root: Path) -> tuple[GameWorldPlay, DeclaredNouns]:
    play, design = _started_play_of_design(root)
    return play, design.nouns


def _started_play_of_design(root: Path) -> tuple[GameWorldPlay, WorldDesign]:
    scenario = _mine_with_stages_and_vote(root)
    loaded = load_scenario(scenario)
    play = GameWorldPlay(
        scenario_path=scenario,
        scenario=loaded,
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=MurmuringActionChoosing(),
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=1,
    )
    play._start(play._start_command)
    return play, loaded.design


def _read(play: GameWorldPlay, question: Callable[[WorldSession], _Answer]) -> _Answer:
    return play._scope.run(question)


def _rider(nouns: DeclaredNouns) -> Callable[[WorldSession], GroupDecision]:
    return lambda session: session.aggregates().group_decision(nouns.group_decision_of(GroupDecisionId("rider")))


def _raised(nouns: DeclaredNouns, name: str) -> Callable[[WorldSession], bool]:
    (flag,) = (flag for flag in nouns.all_flags() if flag.flag_id == FlagId(name))
    return lambda session: session.facts().flags().is_raised(flag)


def _haru_falls(session: WorldSession) -> None:
    session.aggregates().vitals(HARU).take_damage(Damage(10_000), session.facts().now(), WorldHappening())


class TestGameWorldPlayWorldReactions:
    """GameWorldPlay の run の配線で、人が倒れたこと・死んだこと・段階の変化・投票の結果への反応が世界に当たることを保証する。"""

    def test_person_who_fell_stops_voting_but_can_still_be_chosen(self, tmp_path: Path) -> None:
        """全員が全員から選ぶ投票が開いているときに、ハルが倒れて確定すると、ハルは投票する人から外れ、選ばれる人には残る。"""
        play, nouns = _started_play(tmp_path)
        rider = _rider(nouns)
        play._scope.run(lambda session: rider(session).start(EVERYONE, EVERYONE, NoActingPerson(), ANONYMOUS_START))

        play._scope.run(_haru_falls)

        vote = _read(play, lambda session: rider(session).memento())
        assert (HARU in vote.voters, HARU in vote.choices) == (False, True)

    def test_person_who_died_is_decided_dead_placed_as_departed_and_no_longer_chosen(self, tmp_path: Path) -> None:
        """去った人が動き、倒れて 1 tick で死ぬ世界で、全員が全員から選ぶ投票にミオがハルへ入れ、北の竪坑の口でハルが倒れたあと、時間が 1 つ進んでハルが死ぬと、ハルの結末は Died、竪坑の口に去ったハルが置かれ、ハルは選ばれる人から外れてミオの票は戻る。"""
        play, design = _started_play_of_design(tmp_path)
        nouns = design.nouns
        rider = _rider(nouns)
        play._scope.run(lambda session: rider(session).start(EVERYONE, EVERYONE, NoActingPerson(), ANONYMOUS_START))
        play._scope.run(lambda session: rider(session).cast(MIO, VoteFor(HARU)))
        play._scope.run(_haru_falls)

        AcceptWorldTimePassage(play._scope, design)(AcceptWorldTimePassageCommand())

        def after_death(session: WorldSession) -> tuple[object, ...]:
            aggregates = session.aggregates()
            vote = rider(session).memento()
            return (
                aggregates.outcomes().outcome_of(HARU),
                DepartedPerson(HARU) in aggregates.whereabouts().occupants_at(nouns.spot_of(NORTH_SHAFT_HEAD)),
                (HARU in vote.choices, vote.ballots),
            )

        assert _read(play, after_death) == (Died(), True, (False, frozenset()))

    def test_stage_change_applies_leaving_and_entering_effects(self, tmp_path: Path) -> None:
        """待つ段階から発つ段階に入って確定すると、待つ段階を出る効果と発つ段階に入る効果の旗が両方立つ。"""
        play, nouns = _started_play(tmp_path)
        departing = nouns.world_stage_of(WorldStageId("departing"))

        play._scope.run(lambda session: session.aggregates().world_stage().enter(departing, session.facts().now()))

        assert (_read(play, _raised(nouns, "waiting_left")), _read(play, _raised(nouns, "departing_entered"))) == (
            True,
            True,
        )

    @pytest.mark.parametrize(
        ("settle", "raised"),
        [
            pytest.param(
                lambda rider: [rider.cast(voter, VoteFor(MIO)) for voter in EVERYONE], "rider_chosen", id="reached"
            ),
            pytest.param(lambda rider: rider.close(), "rider_undecided", id="unresolved"),
        ],
    )
    def test_group_decision_result_applies_its_effect(
        self, tmp_path: Path, settle: Callable[[GroupDecision], object], raised: str
    ) -> None:
        """「籠に乗る人」の投票で、全員がミオに入れると決まったときの旗が立ち、だれも入れないまま締め切ると決まらなかったときの旗が立つ。"""
        play, nouns = _started_play(tmp_path)
        rider = _rider(nouns)
        play._scope.run(lambda session: rider(session).start(EVERYONE, EVERYONE, NoActingPerson(), ANONYMOUS_START))

        play._scope.run(lambda session: settle(rider(session)))

        assert _read(play, _raised(nouns, raised)) is True
