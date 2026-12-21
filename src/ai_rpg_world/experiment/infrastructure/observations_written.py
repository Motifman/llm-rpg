from __future__ import annotations

from collections.abc import Mapping
from typing import Any, final

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract_json.observation_json import observation_to_json
from ai_rpg_world.experiment.infrastructure.llm_call_capture import LlmCallCapture
from ai_rpg_world.game_world.application.deliver_perception import PerceptionReportReceiver
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.domain.perception import Perceived
from ai_rpg_world.game_world.domain.perception.delivery_rank import DeliveryRank
from ai_rpg_world.game_world.domain.perception.perception_cause import ActionTaken
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import PerceptionDeliveryReport


@final
class ObservationsWritten(PerceptionReportReceiver):
    """1 つの行為や出来事から人ごとに届いた観測を、prompt_dataset に 1 行にまとめて書く。"""

    def __init__(self, exit: ObservationExit, capture: LlmCallCapture) -> None:
        self._exit = exit
        self._capture = capture

    def receive(self, report: PerceptionDeliveryReport) -> None:
        observations = [
            self._fields(perceived, result.rank) for result in report.stimuli for perceived in result.perceived
        ]
        if observations:
            action = report.cause.kind.value if isinstance(report.cause, ActionTaken) else None
            self._capture.record_observations(report.at.value, action, observations)

    def _fields(self, perceived: Perceived, rank: DeliveryRank) -> Mapping[str, Any]:
        observation = self._exit.observation_of(perceived).with_people_named(text_naming_people)
        [route] = observation_to_json(observation)["route"]  # type: ignore[index]
        return {
            "person_id": perceived.perceiver.value,
            "time": observation.time.display,
            "text": observation.body_without_people(),
            "route": route,
            "sense": rank.sense.name,
            "kind": rank.kind.name,
            "stands_out": not rank.stands_back,
            "wants_wake": observation.wants_wake,
        }
