from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.contract import (
    ActionTaken,
    Observation,
    OccurrenceOrder,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.take_chosen_action import ReplyToChosenAction
from ai_rpg_world.game_world.application.world_perception_senses import WorldPerceptionSenses
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.time_and_weather import DayNightDeclaration, NoDayNight
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import WorldId


@final
@dataclass(frozen=True)
class DescribeActionTakenCommand:
    reply: ReplyToChosenAction
    call_id: str


@final
@dataclass(frozen=True)
class ActionTakenForActor:
    """``noticed`` は、その行為について本人が知ったことの観測。``warnings`` は、行為に使わなかった引数の警告の観測。
    ``said`` は、その行為をしながら言った一言の観測。
    """

    taken: ActionTaken
    noticed: Observation | None
    warnings: tuple[Observation, ...] = ()
    said: tuple[Observation, ...] = ()


@final
class DescribeActionTaken:
    def __init__(
        self, world: WorldId, scope: CommandScope, design: WorldDesign, day_night: DayNightDeclaration | NoDayNight
    ) -> None:
        self._world = world
        self._scope = scope
        self._day_night = day_night
        self._clock = design.clock_wording

    def __call__(self, command: DescribeActionTakenCommand) -> ActionTakenForActor:
        # 本文と要約の呼び名と時刻を、同じ時点の世界から作る
        return self._scope.read(lambda facts: self._read(facts, command))

    def _read(self, facts: WorldFacts, command: DescribeActionTakenCommand) -> ActionTakenForActor:
        reply = command.reply
        view = WorldPerceptionSenses(facts).view_for(reply.actor())
        now = facts.now()
        time = self._clock.observed_time_at(now, self._day_night)
        order = OccurrenceOrder(environment=self._world.value, value=now.value)
        taken = ActionTaken(
            call_id=command.call_id,
            action_summary=reply.summary_for_actor(view),
            accepted=reply.succeeded(),
            time=time,
            order=order,
        )
        return ActionTakenForActor(
            taken=taken,
            noticed=reply.noticed_for_actor(view, time, order),
            warnings=reply.warnings_for_actor(time, order),
            said=reply.said_by_actor(view, time, order),
        )
