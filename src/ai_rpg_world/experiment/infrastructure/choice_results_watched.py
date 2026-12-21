from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, final

from ai_rpg_world.experiment.infrastructure.choice_results import CUT_OFF_AND_RESENT
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCallContext


@final
@dataclass(frozen=True)
class ChosenAction:
    world_tick: int
    chooser: str
    tool: str


@final
@dataclass(frozen=True)
class ChoiceWithoutResult:
    world_tick: int
    detail: str


@final
class ChoiceResultsWatched:
    """prompt_dataset のファイルの代わりに記録を受け取り、選んだ行動 1 つに結果が 1 つずつ残ったかを見る。"""

    def __init__(self) -> None:
        self._chosen: dict[str, ChosenAction] = {}
        self._calls: set[str] = set()
        self._results: dict[str, list[Mapping[str, Any]]] = {}
        self._tick_of_result: dict[str, int] = {}

    def record_call(
        self, *, context: PromptDatasetCallContext, output: Mapping[str, Any] | None = None, **_: Any
    ) -> None:
        self._calls.add(context.llm_call_id)
        if output is not None and output["tool"] is not None:
            self._chosen[context.llm_call_id] = ChosenAction(
                context.world_tick or 0, context.character_name or "?", output["tool"]
            )

    def record_turn_result(
        self, *, llm_call_id: str, world_tick: int | None, result: Mapping[str, Any], **_: Any
    ) -> None:
        self._results.setdefault(llm_call_id, []).append(result)
        self._tick_of_result.setdefault(llm_call_id, world_tick or 0)

    def without_result(self, chosen: Sequence[ChosenAction]) -> Iterator[ChoiceWithoutResult]:
        """``chosen`` は、記録とは別に数えた、エージェントが選んだ行動。記録ごと抜けたときに気づくために照らす。"""
        recorded = list(self._chosen.values())
        if recorded != list(chosen):
            yield ChoiceWithoutResult(
                max((one.world_tick for one in chosen), default=0),
                f"選んだ行動は {len(chosen)} 件、呼び出しの記録にあるのは {len(recorded)} 件",
            )
        for call_id, action in self._chosen.items():
            results = self._results.get(call_id, [])
            who = f"{action.chooser} の {action.tool}"
            if not results:
                yield ChoiceWithoutResult(action.world_tick, f"{who} の結果が無い")
            elif len(results) > 1:
                yield ChoiceWithoutResult(action.world_tick, f"{who} の結果が {len(results)} つある")
            # 結果を残さずに次を選ぶと、前の呼び出しは、途中で切れて送り直したものとして記録される
            elif results[0]["outcome"] == CUT_OFF_AND_RESENT:
                yield ChoiceWithoutResult(action.world_tick, f"{who} の結果が無いまま、次の行動を選んだ")
            elif results[0]["tool"] != action.tool:
                yield ChoiceWithoutResult(action.world_tick, f"{who} に、{results[0]['tool']} の結果が付いた")
        for call_id in self._results.keys() - self._calls:
            yield ChoiceWithoutResult(self._tick_of_result[call_id], "呼び出しの記録が無い結果がある")
