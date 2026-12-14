from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.action_reply import ActionRefused, ActionReply
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.action.wait import Wait, WaitCommand
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.action.built_in_attempts import TravelAttempt, WaitAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, GroupDecisionId, PersonId, SpotId
from ai_rpg_world.game_world.domain.world_records import ActionAttemptFailedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")
EVERYONE = frozenset({HARU, PersonId("mio"), PersonId("gen"), PersonId("sayo")})
_VOTE = """
group_decisions:
  rider:
    name: 籠に乗る人
    abstain_allowed: false
    reveals_ballots: false
    voters: { where: { all_of: [] } }
    choices: { where: { all_of: [] } }
    when_started: { announcement: 籠に乗る人を決める投票が始まった。 }
    when_decided: { announcement: "籠に乗る人は{chosen}に決まった。", effect: { no_effect: null } }
    when_undecided: { announcement: 籠に乗る人は決まらなかった。, effect: { no_effect: null } }
"""


class _PerceptionBroken(RuntimeError):
    pass


def _broken_receive(self: DeliverPerceptionOfCommittedEvents, events: tuple[DomainEvent, ...]) -> None:
    raise _PerceptionBroken("perception could not be delivered")


def _started_play(root: Path) -> tuple[GameWorldPlay, WorldDesign]:
    shutil.copytree(_MINE_VILLAGE_V2.parent / "common", root / "common")
    scenario = root / _MINE_VILLAGE_V2.name
    # 倒れたことへの反応が世界に残すもの (投票する人から外れる) を見るため、全員が全員から選ぶ投票を足す
    scenario.write_text(_MINE_VILLAGE_V2.read_text(encoding="utf-8") + _VOTE, encoding="utf-8")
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


def _haru_falls(session: WorldSession) -> None:
    session.aggregates().vitals(HARU).take_damage(Damage(10_000), session.facts().now(), WorldHappening())


def _travel(carry_out: CarryOutAction, design: WorldDesign, spot_id: str) -> ActionReply:
    return StartTravel(carry_out, design)(
        StartTravelCommand(TravelAttempt(HARU, design.nouns.spot_of(SpotId(spot_id))))
    )


class TestGameWorldPlayHandlersSurvivePerceptionFailure:
    """GameWorldPlay の run の配線で、知覚を配る受け口が例外を投げても、確定した出来事に反応するハンドラが動くことを保証する。"""

    def test_reaction_to_a_fall_runs_even_when_perception_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """全員が全員から選ぶ投票が開いている廃坑の山村 v2 で、知覚を配る受け口 (DeliverPerceptionOfCommittedEvents) が例外を投げるようになってからハルが倒れると、受け口の例外は呼び出し元に届き、倒れたことへの反応のハンドラ (WithdrawFromGroupDecisionHandler) も動いてハルは投票する人から外れる。"""
        play, design = _started_play(tmp_path)
        rider = design.nouns.group_decision_of(GroupDecisionId("rider"))
        play._scope.run(
            lambda session: (
                session.aggregates()
                .group_decision(rider)
                .start(EVERYONE, EVERYONE, NoActingPerson(), frozenset(), ANONYMOUS_START)
            )
        )
        monkeypatch.setattr(DeliverPerceptionOfCommittedEvents, "receive", _broken_receive)

        with pytest.raises(_PerceptionBroken):
            play._scope.run(_haru_falls)

        voters = play._scope.run(lambda session: session.aggregates().group_decision(rider).memento().voters)
        assert HARU not in voters and voters == EVERYONE - {HARU}


class TestGameWorldPlayRefusesTravellerQuietly:
    """GameWorldPlay の run の配線で、移動の途中の人の行為が断られても、知覚を配るところで例外が出ないことを保証する。"""

    @pytest.mark.parametrize("attempt", ["wait", "travel"])
    def test_action_of_person_on_the_way_is_refused_as_busy_without_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, attempt: str
    ) -> None:
        """廃坑の山村 v2 でハルが北の竪坑口から雪の峠道 (2 tick) へ歩き出した途中で、待つ、または集会所への移動を試みると、行っている最中 (BUSY) で断られ、断りの出来事 (ActionAttemptFailedEvent) は知覚を配る受け口に 1 件届き、そこで例外は出ない。"""
        refusals_received: list[ActionAttemptFailedEvent] = []
        receive = DeliverPerceptionOfCommittedEvents.receive

        def receive_noting_refusals(self: DeliverPerceptionOfCommittedEvents, events: tuple[DomainEvent, ...]) -> None:
            refusals_received.extend(event for event in events if isinstance(event, ActionAttemptFailedEvent))
            receive(self, events)

        monkeypatch.setattr(DeliverPerceptionOfCommittedEvents, "receive", receive_noting_refusals)
        play, design = _started_play(tmp_path)
        carry_out = CarryOutAction(play._scope, design)
        _travel(carry_out, design, "snow_pass")

        if attempt == "wait":
            reply = Wait(carry_out)(WaitCommand(WaitAttempt(HARU, NoReason())))
        else:
            reply = _travel(carry_out, design, "assembly_hall")

        assert isinstance(reply, ActionRefused) and reply.refusal.reason == Busy()
        assert len(refusals_received) == 1
