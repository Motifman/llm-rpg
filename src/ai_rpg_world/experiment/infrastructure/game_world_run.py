from __future__ import annotations

import dataclasses
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from typing_extensions import assert_never

from ai_rpg_world.being.infrastructure.llm_backstory_writer import LlmBackstoryWriter
from ai_rpg_world.being.infrastructure.llm_episode_writer import LlmEpisodeWriter
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import (
    AuxCallsForwarded,
    GameWorldPlay,
    GameWorldPlayResult,
    GameWorldWriters,
)
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import LITELLM, GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.litellm_client_settings import LiteLlmClientSettings
from ai_rpg_world.experiment.infrastructure.llm_call_capture import (
    BackstoryWriterTellingNoUsableReply,
    CapturedEpisodeWriting,
    EpisodeWriterTellingNoUsableReply,
    LlmCallCapture,
    captured_backstory_writing,
)
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.experiment.infrastructure.outcomes_in_order_decided import OutcomeDecidedInOccurrence
from ai_rpg_world.game_world.domain.person import Died
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.application.play_rounds import ChoosingRefusedForPayment, WorldEnded
from ai_rpg_world.play_session.domain.turn_rounds import ChoosingKeptFailing, RoundLimitReached

GAME_WORLD = "game_world"
WORLD_SQLITE = "world.sqlite"
BEINGS_SQLITE = "beings.sqlite"


def prepare_game_world_play(
    *,
    scenario_path: Path,
    scenario_hash: str,
    settings: GameWorldPlaySettings,
    round_limit: int,
    out_dir: Path | None = None,
    resume_from: Path | None = None,
) -> GameWorldPlay:
    capture = LlmCallCapture()
    if resume_from is not None:
        if out_dir is None:
            raise ValueError("resuming needs an OUT to copy the stopped run into")
        # 前の run の終わりの状態を分析の材料として残すため、写しを開いて続ける
        out_dir.mkdir(parents=True, exist_ok=True)
        for kept in (WORLD_SQLITE, BEINGS_SQLITE):
            shutil.copyfile(resume_from / kept, out_dir / kept)
    return GameWorldPlay(
        scenario_path=scenario_path,
        scenario=load_scenario(scenario_path),
        scenario_hash=scenario_hash,
        settings=settings,
        writers=game_world_writers(settings, capture),
        round_limit=round_limit,
        capture=capture,
        world_path=None if out_dir is None else out_dir / WORLD_SQLITE,
        beings_path=None if out_dir is None else out_dir / BEINGS_SQLITE,
        resuming=resume_from is not None,
    )


def run_summary(result: GameWorldPlayResult) -> dict[str, Any]:
    reasons: list[str] | None = None
    reason = result.stopped.reason
    match reason:
        case WorldEnded():
            outcome = "WORLD_ENDED"
        case RoundLimitReached():
            outcome = "ROUND_LIMIT_REACHED"
        case ChoosingKeptFailing():
            outcome = "CHOOSING_KEPT_FAILING"
            reasons = list(reason.reasons)
        case ChoosingRefusedForPayment():
            outcome = "CHOOSING_REFUSED_FOR_PAYMENT"
            reasons = list(reason.reasons)
        case _:
            assert_never(reason)
    discarded = len(result.stopped.discarded)
    return {
        "world": GAME_WORLD,
        "outcome": outcome,
        "stop_reasons": reasons,
        "last_tick": result.last_tick.value,
        "finished_turns": result.finished_turns,
        "failed_choices": list(result.failed_choices),
        "discarded_choices": discarded,
        "memory_writing_failures": dict(sorted(result.writing_failures.items())),
        "llm_calls_recorded": result.llm_calls_recorded,
        "choices_resent_without_thinking": result.choices_resent_without_thinking,
        "resent_choices_still_without_a_move": result.resent_choices_still_without_a_move,
        "llm_calls_not_recorded": result.llm_calls_not_recorded,
        "choice_results_recorded": result.choice_results_recorded,
        "choice_results_not_recorded": result.choice_results_not_recorded,
        "observations_recorded": result.observations_recorded,
        "observations_not_recorded": result.observations_not_recorded,
        "aux_llm_calls_recorded": result.aux_llm_calls_recorded,
        "aux_llm_calls_not_recorded": result.aux_llm_calls_not_recorded,
        "forgotten_without_backstory": [
            {
                "person": person.value,
                "until_turn": one.until_turn,
                "experience_count": one.experience_count,
                "until_world_tick": one.until_world_tick,
                "at_world_tick": one.at_world_tick,
                "backstory_came_later": one.backstory_came_later,
            }
            for person, one in result.forgotten_without_backstory
        ],
        "outcomes_decided": _outcomes_decided(result.outcomes_decided),
        "refused_handlers": _refused_handlers(result.refused_handlers),
        "refused_actions": _refused_actions(result.refused_actions),
        "misfit_choices": _misfit_choices(result.misfit_choices),
        "stopped_as": result.stopped_as.value,
        "closed_rounds_at_start": result.closed_rounds_at_start,
        "left_environment": [
            {
                "person": left.person.value,
                "experience_count": left.left.episodes.experience_count,
                "written_in_episodes_until": left.left.episodes.written_in_episodes_until,
                "episodes_not_written_because": left.left.episodes.not_written_because,
                "background_finished": left.left.background_finished,
                "late_ranges_dropped": result.late_ranges_dropped.get(left.person, 0),
            }
            for left in result.left_environment
        ],
    }


def _outcomes_decided(outcomes: Sequence[OutcomeDecidedInOccurrence]) -> list[dict[str, Any]]:
    return [
        {
            "person": one.decided.person.value,
            "outcome_id": None
            if isinstance(one.decided.outcome, Died)
            else one.decided.outcome.outcome.outcome_id.value,
            "world_tick": one.decided.at.value,
            "occurrence": one.occurrence,
        }
        for one in outcomes
    ]


def _refused_handlers(refused: Mapping[tuple[str, str], int]) -> dict[str, Any]:
    return {
        "total": sum(refused.values()),
        "counts": [
            {"handler": handler, "error_code": error_code, "count": count}
            for (handler, error_code), count in sorted(refused.items())
        ],
    }


def _refused_actions(refused: Mapping[tuple[str, str], int]) -> dict[str, Any]:
    return {
        "total": sum(refused.values()),
        "counts": [
            {"action": action, "reason": reason, "count": count} for (action, reason), count in sorted(refused.items())
        ],
    }


def _misfit_choices(misfits: Mapping[str, int]) -> dict[str, Any]:
    return {
        "total": sum(misfits.values()),
        "counts": [{"tool": tool, "count": count} for tool, count in sorted(misfits.items())],
    }


def game_world_writers(settings: GameWorldPlaySettings, capture: LlmCallCapture) -> GameWorldWriters:
    if settings.llm_client != LITELLM:
        return GameWorldWriters(
            action_choosing=MurmuringActionChoosing(),
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        )
    aux_calls = AuxCallsForwarded()
    client = LiteLLMClient.from_settings(
        LiteLlmClientSettings.from_runtime_config(settings.llm_values), aux_call_sink=aux_calls
    )
    # キーが無いと、run を始めてから全員の選択と書き起こしが落ち続ける
    if not client.can_call():
        raise ValueError("OPENAI_API_KEY is not set. The game world needs it to call the LLM")
    return GameWorldWriters(
        action_choosing=client,
        episode_writer=EpisodeWriterTellingNoUsableReply(LlmEpisodeWriter(CapturedEpisodeWriting(client, capture))),
        backstory_writer=BackstoryWriterTellingNoUsableReply(
            LlmBackstoryWriter(captured_backstory_writing(client, capture))
        ),
        aux_calls=aux_calls,
    )


def aux_call_payload(call: AuxLlmCall) -> dict[str, Any]:
    return {**dataclasses.asdict(call), "component": call.component.value}
