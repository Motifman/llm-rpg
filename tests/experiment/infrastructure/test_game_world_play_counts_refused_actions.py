from __future__ import annotations

import hashlib
import shutil
import threading
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, PreconditionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.action.built_in_attempts import TravelAttempt, WaitAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.condition.condition import HiddenFailure
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.exception.whereabouts_exception import NoRouteToDestinationException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")
_EVERY_REASON = {
    ("WAIT", "BUSY"): 1,
    ("TRAVEL", "PRECONDITION"): 1,
    ("TRAVEL", NoRouteToDestinationException.error_code): 2,
}
_LIGHT_THE_LAMP = ("interact", {"target": "カンテラ", "how": "油を足して灯す"})


@final
class _AnsweringByRound(ActionChoosingCompletion):
    def __init__(self, *answers: tuple[str, dict[str, object]]) -> None:
        self._lock = threading.Lock()
        self._answers = answers
        self._calls = 0

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._calls += 1
            calls = self._calls
        tool_name, arguments = self._answers[min((calls - 1) // 4, len(self._answers) - 1)]
        return ActionChoosingReply(
            tool_call=ToolCallReply(tool_name=tool_name, arguments=arguments, call_id=f"answer_{calls}")
        )


def _refused(attempt: ActionAttempt, reason: Busy | PreconditionRefusal | WorldStateRefusal) -> ActionRefusal:
    return ActionRefusal(attempt=attempt, reason=reason, text=TextWithUnassignedPeople("断られた。").about({}))


def _note_refused_of_every_reason(session: WorldSession) -> None:
    facts = session.facts()
    snow_pass = facts.nouns().spot_of(SpotId("snow_pass"))
    for refusal in (
        _refused(WaitAttempt(HARU, NoReason()), Busy(TextWithUnassignedPeople("待っている").about({}))),
        _refused(TravelAttempt(HARU, snow_pass), PreconditionRefusal(HiddenFailure(ConditionPath.root()))),
        _refused(TravelAttempt(HARU, snow_pass), WorldStateRefusal(RefusalCode.of(NoRouteToDestinationException("")))),
        _refused(TravelAttempt(HARU, snow_pass), WorldStateRefusal(RefusalCode.of(NoRouteToDestinationException("")))),
    ):
        situation = ActorSituation.of(refusal.attempt, facts)
        session.latest_actions().note_failed_attempt(refusal, situation, facts.now())


@final
class _ChoosingThatFirstNotesRefusals(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._murmuring = MurmuringActionChoosing()
        self.play: GameWorldPlay | None = None

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self.play is not None:
            play, self.play = self.play, None
            play._scope.run(_note_refused_of_every_reason)
        return self._murmuring.choose_action(messages, tools, reasoning_off=reasoning_off)


def _play(root: Path, choosing: ActionChoosingCompletion, *, round_limit: int, resuming: bool = False) -> GameWorldPlay:
    shutil.copytree(_MINE_VILLAGE_V2.parent / "common", root / "common", dirs_exist_ok=True)
    scenario = root / _MINE_VILLAGE_V2.name
    shutil.copyfile(_MINE_VILLAGE_V2, scenario)
    return GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=round_limit,
        turns_at_once=False,
        world_path=root / "world.sqlite",
        beings_path=root / "beings.sqlite",
        resuming=resuming,
    )


def _play_noting_refusals_first(root: Path, *, resuming: bool = False) -> GameWorldPlay:
    choosing = _ChoosingThatFirstNotesRefusals()
    play = _play(root, choosing, round_limit=1, resuming=resuming)
    choosing.play = play
    return play


class TestGameWorldPlayCountsRefusedActions:
    """GameWorldPlay の run の配線で、世界に断られた行為が行為の種類と理由ごとに、選べなかった選択がツールの名前ごとに、遊びの結果へ別々に残ることを保証する。"""

    def test_lighting_the_lamp_again_while_it_burns_is_counted_as_precondition(self, tmp_path: Path) -> None:
        """廃坑の山村 v2 で全員が 3 巡り続けて「カンテラ」に「油を足して灯す」を選ぶと、灯が残っているうちに油を足そうとした 4 人が前提条件で断られ、遊びの結果に (INTERACT_WITH_CARRIED_ITEM, PRECONDITION) が 4 回と残り、選べなかった選択は空のまま。"""
        play = _play(tmp_path, _AnsweringByRound(_LIGHT_THE_LAMP), round_limit=3)

        result = play.play()

        assert (result.refused_actions, result.misfit_choices) == (
            {("INTERACT_WITH_CARRIED_ITEM", "PRECONDITION"): 4},
            {},
        )

    def test_refusals_of_every_reason_are_counted_by_action_kind_and_reason(self, tmp_path: Path) -> None:
        """run の最初の選択の最中に、ハルの待つがほかの行為の最中で (Busy)、雪の峠道への移動が前提条件で 1 回、世界の状態 (NO_ROUTE) で 2 回断られたと世界に残ると、遊びの結果に 3 種類の理由がそれぞれの行為の種類と理由の組で数えられる。"""
        result = _play_noting_refusals_first(tmp_path).play()

        assert result.refused_actions == _EVERY_REASON

    def test_resumed_run_counts_only_its_own_refusals(self, tmp_path: Path) -> None:
        """最初の選択の最中に 3 種類の理由で 4 回断られた run を止め、同じ world.sqlite と beings.sqlite から続けた run でも同じく 4 回断られると、続けた run の結果には前の run の分を足さずに 4 回分だけが残る。"""
        first = _play_noting_refusals_first(tmp_path).play()

        resumed = _play_noting_refusals_first(tmp_path, resuming=True).play()

        assert (first.refused_actions, resumed.refused_actions) == (_EVERY_REASON, _EVERY_REASON)

    def test_choices_fitting_no_offered_action_are_counted_by_tool_name_apart_from_refusals(
        self, tmp_path: Path
    ) -> None:
        """廃坑の山村 v2 で全員が 1 巡り目に無いツール「fly」を、2 巡り目にどこにも無い「月」への travel_to を選ぶと、遊びの結果の選べなかった選択に fly と travel_to が 4 回ずつ残り、世界に断られた行為は空のまま。"""
        play = _play(tmp_path, _AnsweringByRound(("fly", {}), ("travel_to", {"destination": "月"})), round_limit=2)

        result = play.play()

        assert (result.misfit_choices, result.refused_actions) == ({"fly": 4, "travel_to": 4}, {})

    def test_run_without_refusals_counts_none(self, tmp_path: Path) -> None:
        """全員がふつうの声で「ふむ」とつぶやくだけで 2 巡り回った run では、世界に断られた行為も選べなかった選択も空。"""
        play = _play(tmp_path, MurmuringActionChoosing(), round_limit=2)

        result = play.play()

        assert (result.refused_actions, result.misfit_choices) == ({}, {})
