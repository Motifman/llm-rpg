from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from scripts.fuzz_scenario_with_random_agents import (  # noqa: E402
    DECISION_CLOSED,
    DECISION_STARTED,
    DIED,
    FELL,
    OUTCOME_DECIDED,
    PATHS,
    STAGE_CHANGED,
    FuzzResult,
    PathsTakenCounted,
    run_random_agents_in_game_world,
    summarize,
)

from ai_rpg_world.eventing import new_event_stamp  # noqa: E402
from ai_rpg_world.game_world.domain.person.life_state import Starvation  # noqa: E402
from ai_rpg_world.game_world.domain.person.person_outcomes import Died, PersonOutcomeDecidedEvent  # noqa: E402
from ai_rpg_world.game_world.domain.person.person_vitals_events import PersonDiedEvent, PersonFellEvent  # noqa: E402
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.group_decision_id import GroupDecisionId  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.world_id import WorldId  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.world_stage_id import WorldStageId  # noqa: E402
from ai_rpg_world.game_world.domain.world_progress.group_decision import (  # noqa: E402
    GroupDecisionReachedEvent,
    GroupDecisionUnresolvedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.world_stage import WorldStageChangedEvent  # noqa: E402

_STATION_DRILL_V2 = _REPO_ROOT / "data" / "scenarios" / "station_drill_v2.yaml"
_PROFILE = _REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json"
_WORLD = WorldId("station#1")
_HAL = PersonId("hal")
_IDA = PersonId("ida")
_NOW = WorldTick(3)


def _counted(*events: object) -> dict[str, int]:
    paths = PathsTakenCounted()
    paths.receive(events)
    return paths.counts()


def _taken(**counts: int) -> dict[str, int]:
    return {path: 0 for path in PATHS} | {
        {
            "fell": FELL,
            "died": DIED,
            "stage": STAGE_CHANGED,
            "started": DECISION_STARTED,
            "closed": DECISION_CLOSED,
            "outcome": OUTCOME_DECIDED,
        }[key]: value
        for key, value in counts.items()
    }


class TestPathsTakenCounted:
    """PathsTakenCounted が、確定した世界のドメインイベントを道筋ごとの回数に数えることを保証する。"""

    def test_fall_and_death_count_as_their_own_paths(self) -> None:
        """人が倒れたイベントと死んだイベントを 1 件ずつ渡すと、倒れた 1 回・死んだ 1 回で、ほかの道筋は 0 回になる。"""
        counts = _counted(
            PersonFellEvent(**new_event_stamp(), person=_HAL, fell_at=_NOW, cause=Starvation()),
            PersonDiedEvent(**new_event_stamp(), person=_HAL, died_at=_NOW),
        )

        assert counts == _taken(fell=1, died=1)

    def test_both_a_reached_and_an_unresolved_decision_count_as_closed(self) -> None:
        """投票が決まったイベントと、決まらずに締まったイベントは、どちらも「投票が締まった」に数える。"""
        decision = GroupDecisionId("ejection")
        counts = _counted(
            GroupDecisionReachedEvent(**new_event_stamp(), decision_id=decision, chosen=_HAL, ballots=frozenset()),
            GroupDecisionUnresolvedEvent(**new_event_stamp(), decision_id=decision, ballots=frozenset()),
        )

        assert counts == _taken(closed=2)

    def test_stage_change_and_decided_outcomes_are_counted(self) -> None:
        """段階が変わったイベント 1 件と、2 人の結末が決まったイベントを渡すと、段階が変わった 1 回・結末が決まった人 2 人になる。"""
        counts = _counted(
            WorldStageChangedEvent(
                **new_event_stamp(),
                world_id=_WORLD,
                before=WorldStageId("free_time"),
                after=WorldStageId("meeting"),
                at=_NOW,
            ),
            PersonOutcomeDecidedEvent(**new_event_stamp(), world=_WORLD, person=_HAL, outcome=Died(), at=_NOW),
            PersonOutcomeDecidedEvent(**new_event_stamp(), world=_WORLD, person=_IDA, outcome=Died(), at=_NOW),
        )

        assert counts == _taken(stage=1, outcome=2)


def _result(seed: int, paths_taken: dict[str, int] | None) -> FuzzResult:
    return FuzzResult(scenario="station_drill_v2", seed=seed, max_world_ticks=40, paths_taken=paths_taken)


class TestPathsTakenInTheReport:
    """fuzz の結果の行とまとめが、道筋を通った回数を出し、0 回の道筋を見ていないと分かる形で出すことを保証する。"""

    def test_seed_line_shows_every_path_count(self) -> None:
        """シードの行に、道筋ごとの回数が paths= に続けて並ぶ。0 回の道筋も省かない。"""
        line = _result(0, _taken(fell=2, stage=4)).report()

        assert line.startswith("OK ")
        assert "paths=倒れた:2,死んだ:0,段階が変わった:4,投票が開いた:0,投票が締まった:0,結末が決まった人:0" in line

    def test_summary_adds_up_seeds_and_marks_paths_not_taken(self) -> None:
        """まとめは道筋ごとに全シードの回数を足して通ったシードの数を添え、どのシードでも 0 回の道筋は「この道筋は見ていない」と出す。"""
        summary = summarize([_result(0, _taken(fell=2, outcome=1)), _result(1, _taken(fell=1))])

        lines = summary.splitlines()
        assert "== station_drill_v2: 通った道筋 (2 run の合計)" in lines
        assert "  倒れた: 3 回 (2 シードで通った)" in lines
        assert "  結末が決まった人: 1 人 (1 シードで通った)" in lines
        assert "  死んだ: 0 回 (この道筋は見ていない)" in lines
        assert "  投票が締まった: 0 回 (この道筋は見ていない)" in lines

    def test_old_world_results_show_no_paths(self) -> None:
        """道筋を数えない古い世界の結果だけなら、まとめに通った道筋の節を出さない。"""
        summary = summarize([_result(0, None)])

        assert "通った道筋" not in summary


class TestPathsTakenInTheGameWorldFuzz:
    """新しい世界の fuzz が、run の確定したドメインイベントを道筋の数えに渡していることを保証する。"""

    def test_station_drill_v2_opens_a_meeting_within_ticks(self) -> None:
        """観測所 v2 をシード 0 で 3 巡り回すと、話し合いの段階に 1 度変わって投票が 1 度開き、どちらも 1 回に数えられる (2 度届けば 2 回になって落ちる)。"""
        result = run_random_agents_in_game_world(_STATION_DRILL_V2, seed=0, max_world_ticks=3, profile_path=_PROFILE)

        assert result.paths_taken is not None
        assert (result.paths_taken[STAGE_CHANGED], result.paths_taken[DECISION_STARTED]) == (1, 1)
