"""古い世界のシナリオを、ターンを回す配線とつないで開く。古い世界の試験だけが使う。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ai_rpg_world.application.intent.action_failed_observation_emitter import ActionFailedObservationEmitter
from ai_rpg_world.application.intent.intent_id_generator import IntentIdGenerator
from ai_rpg_world.application.llm.contracts.interfaces import ILLMPlayerResolver
from ai_rpg_world.application.llm.ports.llm_client_port import ILLMClient
from ai_rpg_world.application.llm.services.world_llm_prompt import CharacterPromptInput
from ai_rpg_world.application.llm.services.world_llm_turn.wiring import WorldLlmWiring
from ai_rpg_world.application.llm.wiring._llm_client_factory import create_llm_client_from_config
from ai_rpg_world.application.llm.wiring._typed_judgment_factory import create_typed_judgment_port_from_config
from ai_rpg_world.application.llm.wiring.resolved_runtime_config import ResolvedLlmRuntimeConfig
from ai_rpg_world.application.observation.services.heartbeat_observation_emitter import HeartbeatObservationEmitter
from ai_rpg_world.application.observation.services.observation_appender import ObservationAppender
from ai_rpg_world.application.observation.services.observation_turn_scheduler import ObservationTurnScheduler
from ai_rpg_world.application.world_runtime.world_runtime import WorldRuntime, create_world_runtime
from ai_rpg_world.domain.player.value_object.player_id import PlayerId


@dataclass
class OldWorldSession:
    runtime: WorldRuntime
    llm_wiring: WorldLlmWiring


@dataclass(frozen=True)
class _EveryoneSpawned(ILLMPlayerResolver):
    player_ids: frozenset[int]

    def is_llm_controlled(self, player_id: PlayerId) -> bool:
        return player_id.value in self.player_ids


def open_old_world_session(
    scenario_path: Path,
    *,
    character_name: str,
    runtime_config: ResolvedLlmRuntimeConfig | None = None,
    llm_client: ILLMClient | None = None,
) -> OldWorldSession:
    """llm_client を渡さなければ、runtime_config (省くと環境変数) が選んだものを使う。"""
    runtime = create_world_runtime(
        scenario_path,
        world_character=CharacterPromptInput(character_id="character", name=character_name),
        config=runtime_config,
    )
    config = runtime._runtime_config
    assert config is not None
    spawned = tuple(int(spawn.player_id) for spawn in runtime.scenario.player_spawns)
    appender = ObservationAppender(runtime._obs_buffer)
    wiring = WorldLlmWiring(
        runtime=runtime,
        observation_buffer=runtime._obs_buffer,
        llm_client=create_llm_client_from_config(config, aux_call_sink=runtime._aux_llm_call_sink),
        typed_judgment_port=create_typed_judgment_port_from_config(config, aux_call_sink=runtime._aux_llm_call_sink),
        llm_session_run_id=uuid.uuid4().hex[:12],
        llm_session_world_id=scenario_path.stem,
    )
    if llm_client is not None:
        wiring.llm_client = llm_client
    scheduler = ObservationTurnScheduler(
        turn_trigger=wiring.llm_turn_trigger, llm_player_resolver=_EveryoneSpawned(frozenset(spawned))
    )

    def is_traveling(player_id: PlayerId) -> bool:
        status = runtime._player_status_repo.find_by_id(player_id)
        navigation = None if status is None else status.spot_navigation_state
        return navigation is not None and navigation.is_traveling

    wiring.attach_action_failed_wiring(
        emitter=ActionFailedObservationEmitter(
            observation_appender=appender, turn_scheduler=scheduler, time_label_provider=wiring._time_label
        ),
        generator=IntentIdGenerator(),
    )
    runtime.set_simulation_llm_turn_trigger(wiring.llm_turn_trigger)
    runtime.set_simulation_heartbeat_emitter(
        HeartbeatObservationEmitter(
            appender,
            scheduler,
            lambda: tuple(PlayerId(player_id) for player_id in spawned),
            time_label_provider=lambda _tick: wiring._time_label(),
            interval_ticks=config.llm_idle_timeout_ticks,
            is_traveling_provider=is_traveling,
            failure_isolator=runtime.world_tick_failure_isolator,
        )
    )
    runtime.set_observation_turn_scheduler(scheduler)
    runtime._travel_stage.add_arrival_observer(wiring.llm_turn_trigger.schedule_turn)
    return OldWorldSession(runtime=runtime, llm_wiring=wiring)


def snapshot_wiring_of(runtime: WorldRuntime) -> Any:
    """ExperimentSnapshotSession に渡す、runtime が持つ保存先の並び。"""
    return SimpleNamespace(
        being_repository=runtime._aux_being_repository,
        being_attachment_resolver=runtime.aux_being_resolver,
        player_beings=runtime._player_beings,
        being_environment=runtime._being_environment,
        acquaintance_store=runtime._acquaintance_store,
        being_episode_store=runtime._being_episode_store,
        being_memo_store=runtime._being_memo_store,
        memory_turn_clock=runtime._memory_turn_clock,
        being_short_term_memory_store=runtime._being_short_term_memory_store,
        being_visited_places_store=runtime._being_visited_places_store,
    )
