"""巡りの途中で追放が決まった人が、残っている手番で何を見て、選んだ行動がどうなるかを、本物の run の配線で保証する (#2738)。"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.domain.person import PersonOutcomeDecidedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.experiment.infrastructure.station_drill_near_the_end import memories, speak
from tests.experiment.infrastructure.station_play_following_a_plan import EVERYONE

_STATION_DRILL = Path(__file__).parents[3] / "data" / "scenarios" / "station_drill_v2.yaml"
_LAST_WORDS = "私はインポスターじゃない"


class _SakiIsVotedOut(ActionChoosingCompletion):
    """モリが集会を開き、サキはジンに、ほかの 7 人はサキに入れる。票を入れ終えたサキは、自分の追放が決まるまで返事をせずに、最後の言葉を言う。"""

    def __init__(self, *, saki_waits_for_the_verdict: bool) -> None:
        self._saki_waits = saki_waits_for_the_verdict
        self._ejected = threading.Event()
        self._not_voted = set(EVERYONE)
        self.prompts: dict[str, list[str]] = {name: [] for name in EVERYONE}

    def receive(self, events: Sequence[DomainEvent]) -> None:
        if any(isinstance(event, PersonOutcomeDecidedEvent) for event in events):
            self._ejected.set()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        [name] = [name for name in EVERYONE if f"あなたは{name}、" in messages[0]["content"]]
        prompt = messages[-1]["content"]
        self.prompts[name].append(prompt)
        turn = len(self.prompts[name])
        if turn == 1 and name == "モリ":
            return _calls("interact", target="緊急招集ボタン", how="緊急招集ボタンを押す")
        if name == "サキ" and turn == 3:
            if self._saki_waits:
                assert self._ejected.wait(10), "サキ was not voted out while choosing"
            return speak(_LAST_WORDS)
        if 'vote "追放の投票"' in prompt and name in self._not_voted:
            self._not_voted.remove(name)
            return _calls("vote", decision="追放の投票", choice="ジン" if name == "サキ" else "サキ")
        return _calls("wait")


def _calls(tool: str, **arguments: str) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=dict(arguments), call_id="call"))


@pytest.mark.parametrize("at_once", [True, False], ids=["at_once", "one_by_one"])
def test_person_ejected_before_their_turn_sees_where_they_are_and_is_refused(tmp_path: Path, at_once: bool) -> None:
    """集会で最後の票が入ってサキの追放が決まったあとに、同じ巡りのサキの番が来る。サキのプロンプトには追放前の【現在地と周囲】が出ていて、言おうとした言葉は世界に断られ、誰にも届かない。サキには、体が動かなかったことと追放されたことが残り、次の手番は来ない。"""
    choosing = _SakiIsVotedOut(saki_waits_for_the_verdict=at_once)
    play = GameWorldPlay(
        scenario_path=_STATION_DRILL,
        scenario=load_scenario(_STATION_DRILL),
        scenario_hash=hashlib.sha256(_STATION_DRILL.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=4,
        turns_at_once=at_once,
        world_path=tmp_path / "world.sqlite",
        beings_path=tmp_path / "beings.sqlite",
    )
    play.watch_committed_events(choosing)

    result = play.play()

    assert len(choosing.prompts["サキ"]) == 3
    assert "【現在地と周囲】\n現在地: 集会室" in choosing.prompts["サキ"][-1]
    assert result.refused_actions == {("SPEAK", "ACTOR_CANNOT_ACT"): 1}
    remembered = {being_id: texts for being_id, (texts, _) in memories(tmp_path).items()}
    refused, ejected = "体が動かなかった。", "あなたは投票で追放され、この場から退いた。"
    assert [text for text in remembered.pop(BeingId("saki")) if text in (refused, ejected)] == [refused, ejected]
    assert not any(_LAST_WORDS in text for texts in remembered.values() for text in texts)
    assert any("サキが追放された。" in text for texts in remembered.values() for text in texts)
