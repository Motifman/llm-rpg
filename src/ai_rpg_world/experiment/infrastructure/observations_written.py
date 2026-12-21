from __future__ import annotations

from collections.abc import Mapping
from typing import Any, final

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import ReaderInText, TextWithPeople
from ai_rpg_world.being.contract_json.observation_json import observation_to_json
from ai_rpg_world.experiment.infrastructure.llm_call_capture import LlmCallCapture
from ai_rpg_world.game_world.application.deliver_perception import PerceptionReportReceiver
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.domain.perception import Perceived
from ai_rpg_world.game_world.domain.perception.delivery_rank import DeliveryRank
from ai_rpg_world.game_world.domain.perception.perception_cause import ActionFailed, ActionTaken, PerceptionCause
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import PerceptionDeliveryReport


def _action_kind(cause: PerceptionCause) -> str | None:
    return cause.kind.value if isinstance(cause, ActionTaken | ActionFailed) else None


def _names_reader(body: TextWithPeople | str) -> bool:
    return isinstance(body, TextWithPeople) and any(isinstance(person, ReaderInText) for person in body.people.values())


@final
class ObservationsWritten(PerceptionReportReceiver):
    """1 つの行為や出来事から人ごとに届いた観測を、prompt_dataset に 1 行にまとめて書く。"""

    def __init__(self, exit: ObservationExit, capture: LlmCallCapture) -> None:
        self._exit = exit
        self._capture = capture

    def receive(self, report: PerceptionDeliveryReport) -> None:
        if any(result.perceived for result in report.stimuli):
            self._capture.record_observations(lambda: self._row(report))

    def _row(self, report: PerceptionDeliveryReport) -> Mapping[str, Any]:
        return {
            "world_tick": report.at.value,
            "action_kind": _action_kind(report.cause),
            "observations": [
                self._fields(perceived, result.rank) for result in report.stimuli for perceived in result.perceived
            ],
        }

    def _fields(self, perceived: Perceived, rank: DeliveryRank) -> Mapping[str, Any]:
        unnamed = self._exit.observation_of(perceived)
        observation = unnamed.with_people_named(text_naming_people)
        [route] = observation_to_json(observation)["route"]  # type: ignore[index]
        return {
            "person_id": perceived.perceiver.value,
            "time": observation.time.display,
            "text": observation.body_without_people(),
            "names_reader": _names_reader(unnamed.body),
            "route": route,
            "sense": rank.sense.name,
            "kind": rank.kind.name,
            "stands_out": not rank.stands_back,
            "wants_wake": observation.wants_wake,
        }
