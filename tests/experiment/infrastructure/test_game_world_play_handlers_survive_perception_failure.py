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
from ai_rpg_world.game_world.application.action.action_reply import ActionRefused, ActionReply
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.action.wait import Wait, WaitCommand
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.built_in_attempts import TravelAttempt, WaitAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person import Died, WorldHappening
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId, SpotId, Ticks
from ai_rpg_world.game_world.domain.world_records import ActionAttemptFailedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")


class _PerceptionBroken(RuntimeError):
    pass


def _broken_receive(self: DeliverPerceptionOfCommittedEvents, events: tuple[DomainEvent, ...]) -> None:
    raise _PerceptionBroken("perception could not be delivered")


def _started_play(root: Path) -> tuple[GameWorldPlay, WorldDesign]:
    shutil.copytree(_MINE_VILLAGE_V2.parent / "common", root / "common")
    scenario = root / _MINE_VILLAGE_V2.name
    shutil.copyfile(_MINE_VILLAGE_V2, scenario)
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


def _haru_dies_where_he_fell(session: WorldSession) -> None:
    facts = session.facts()
    session.aggregates().vitals(HARU).pass_time(facts.now(), DeathRule(grace=Ticks(0)), facts.rules().hunger)


def _travel(carry_out: CarryOutAction, design: WorldDesign, spot_id: str) -> ActionReply:
    return StartTravel(carry_out, design)(
        StartTravelCommand(TravelAttempt(HARU, design.nouns.spot_of(SpotId(spot_id))))
    )


class TestGameWorldPlayHandlersSurvivePerceptionFailure:
    """GameWorldPlay の run の配線で、知覚を配る受け口が例外を投げても、確定した出来事に反応するハンドラが動くことを保証する。"""

    def test_death_outcome_is_decided_even_when_perception_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """廃坑の山村 v2 でハルが倒れたあと、知覚を配る受け口 (DeliverPerceptionOfCommittedEvents) が例外を投げるようになってからハルが死ぬと、受け口の例外は呼び出し元に届き、死への反応のハンドラは動いてハルの結末は Died になる。"""
        play, _ = _started_play(tmp_path)
        play._scope.run(_haru_falls)
        monkeypatch.setattr(DeliverPerceptionOfCommittedEvents, "receive", _broken_receive)

        with pytest.raises(_PerceptionBroken):
            play._scope.run(_haru_dies_where_he_fell)

        assert play._scope.run(lambda session: session.aggregates().outcomes().outcome_of(HARU)) == Died()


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
