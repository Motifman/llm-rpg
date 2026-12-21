from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

import scripts.fuzz_scenario_with_random_agents as fuzz  # noqa: E402
from scripts.fuzz_scenario_with_random_agents import (  # noqa: E402
    DECISION_CLOSED,
    DECISION_STARTED,
    DEFAULT_ROUNDS,
    DIED,
    FELL,
    OUTCOME_DECIDED,
    PATHS,
    STAGE_CHANGED,
    FuzzResult,
    PathsTakenCounted,
    chain_for,
    declared_outcome_ids,
    main,
    paths_not_declared,
    rounds_for,
    run_random_agents_in_game_world,
    summarize,
)

from ai_rpg_world.eventing import new_event_stamp  # noqa: E402
from ai_rpg_world.game_world.domain.person.life_state import DiedAfterFalling, Starvation  # noqa: E402
from ai_rpg_world.game_world.domain.person.person_outcomes import (  # noqa: E402
    DeclaredOutcome,
    Died,
    PersonOutcomeDecidedEvent,
)
from ai_rpg_world.game_world.domain.person.person_vitals_events import PersonDiedEvent, PersonFellEvent  # noqa: E402
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.group_decision_id import GroupDecisionId  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.outcome_id import OutcomeId  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.world_id import WorldId  # noqa: E402
from ai_rpg_world.game_world.domain.value_object.world_stage_id import WorldStageId  # noqa: E402
from ai_rpg_world.game_world.domain.world_progress.group_decision import (  # noqa: E402
    GroupDecisionReachedEvent,
    GroupDecisionUnresolvedEvent,
)
from ai_rpg_world.game_world.domain.world_progress.world_stage import WorldStageChangedEvent  # noqa: E402
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario  # noqa: E402
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_STATION_DRILL_V2 = _REPO_ROOT / "data" / "scenarios" / "station_drill_v2.yaml"
_MINE_VILLAGE_V2 = _REPO_ROOT / "data" / "scenarios" / "mine_village_v2.yaml"
_FORBIDDEN_LIBRARY_V2 = _REPO_ROOT / "data" / "scenarios" / "forbidden_library_v2.yaml"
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
            PersonFellEvent(**new_event_stamp(), person=_HAL, fell_at=_NOW, cause=Starvation(), happened=UNWATCHED),
            PersonDiedEvent(**new_event_stamp(), person=_HAL, died_at=_NOW, how=DiedAfterFalling(), happened=UNWATCHED),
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


def _result(seed: int, paths_taken: dict[str, int] | None, not_declared: frozenset[str] = frozenset()) -> FuzzResult:
    return FuzzResult(
        scenario="station_drill_v2",
        seed=seed,
        max_world_ticks=40,
        paths_taken=paths_taken,
        paths_not_declared=not_declared,
    )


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

    def test_paths_the_scenario_does_not_declare_are_told_apart_from_paths_not_taken(self) -> None:
        """シナリオが宣言していない道筋は、シードの行でもまとめでも「シナリオに無い」と出し、「見ていない」とは出さない。"""
        not_declared = frozenset({DECISION_STARTED, DECISION_CLOSED})
        results = [_result(0, _taken(), not_declared), _result(1, _taken(), not_declared)]

        line = results[0].report()
        summary = summarize(results).splitlines()

        assert "投票が開いた:シナリオに無い,投票が締まった:シナリオに無い" in line
        assert "  投票が開いた: シナリオに無い" in summary
        assert "  投票が締まった: シナリオに無い" in summary
        assert "  段階が変わった: 0 回 (この道筋は見ていない)" in summary

    def test_runs_without_counts_show_no_paths(self) -> None:
        """道筋を数えずに落ちた run の結果だけなら、まとめに通った道筋の節を出さない。"""
        summary = summarize([_result(0, None)])

        assert "通った道筋" not in summary


class TestPathsTakenInTheGameWorldFuzz:
    """新しい世界の fuzz が、run の確定したドメインイベントを道筋の数えに渡していることを保証する。"""

    def test_station_drill_v2_opens_a_meeting_within_ticks(self) -> None:
        """観測所 v2 をシード 0 で 3 巡り回すと、話し合いの段階に 1 度変わって投票が 1 度開き、どちらも 1 回に数えられる (2 度届けば 2 回になって落ちる)。"""
        result = run_random_agents_in_game_world(_STATION_DRILL_V2, seed=0, max_world_ticks=3, profile_path=_PROFILE)

        assert result.paths_taken is not None
        assert (result.paths_taken[STAGE_CHANGED], result.paths_taken[DECISION_STARTED]) == (1, 1)


class TestPathsNotDeclared:
    """paths_not_declared が、世界の宣言 (段階・投票) からシナリオに無い道筋を決めることを保証する。"""

    def test_mine_village_v2_declares_neither_stages_nor_group_decisions(self) -> None:
        """段階も投票も宣言しない廃坑の山村 v2 では、段階が変わった・投票が開いた・投票が締まったがシナリオに無い。"""
        nouns = load_scenario(_MINE_VILLAGE_V2).design.nouns

        assert paths_not_declared(nouns) == {STAGE_CHANGED, DECISION_STARTED, DECISION_CLOSED}

    def test_station_drill_v2_declares_every_path(self) -> None:
        """段階と投票を宣言する観測所 v2 では、シナリオに無い道筋は無い。"""
        nouns = load_scenario(_STATION_DRILL_V2).design.nouns

        assert paths_not_declared(nouns) == frozenset()

    def test_fuzz_run_of_mine_village_v2_carries_the_paths_it_does_not_declare(self) -> None:
        """廃坑の山村 v2 を 1 巡り回した結果は、段階と投票の 3 つの道筋をシナリオに無いものとして持つ。"""
        result = run_random_agents_in_game_world(_MINE_VILLAGE_V2, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert result.paths_not_declared == {STAGE_CHANGED, DECISION_STARTED, DECISION_CLOSED}


class TestRoundsPerScenario:
    """fuzz の巡りの数が、明示した --ticks を優先し、省くとシナリオごとの表で決まることを保証する。"""

    def test_forbidden_library_v2_defaults_to_90_rounds(self) -> None:
        """--ticks を省くと、禁書庫 v2 は結末の決まる tick 80 を越える 90 巡りになる。"""
        assert rounds_for(_FORBIDDEN_LIBRARY_V2, None) == 90

    def test_mine_village_v2_defaults_to_80_rounds(self) -> None:
        """--ticks を省くと、廃坑の山村 v2 は、奥で倒れた人が 30 巡り後に死ぬところまで届く 80 巡りになる。"""
        assert rounds_for(_MINE_VILLAGE_V2, None) == 80

    def test_scenario_not_in_the_table_uses_the_default(self) -> None:
        """表に無い観測所 v2 は、--ticks を省くと既定の 40 巡りになる。"""
        assert (rounds_for(_STATION_DRILL_V2, None), DEFAULT_ROUNDS) == (40, 40)

    def test_explicit_ticks_win_over_the_table(self) -> None:
        """--ticks に 5 を渡すと、表に載った禁書庫 v2 でも 5 巡りになる。"""
        assert rounds_for(_FORBIDDEN_LIBRARY_V2, 5) == 5

    def test_main_runs_each_scenario_with_its_own_rounds(self, monkeypatch) -> None:
        """--ticks を省いて禁書庫 v2 と観測所 v2 を渡すと、main はそれぞれ 90 巡りと 40 巡りで回す。"""
        asked: dict[str, int] = {}

        def fake(scenario: Path, *, seed: int, max_world_ticks: int, profile_path: Path) -> FuzzResult:
            asked[scenario.stem] = max_world_ticks
            return FuzzResult(scenario=scenario.stem, seed=seed, max_world_ticks=max_world_ticks)

        monkeypatch.setattr(fuzz, "run_random_agents_in_game_world", fake)

        code = main(["--scenario", str(_FORBIDDEN_LIBRARY_V2), "--scenario", str(_STATION_DRILL_V2), "--seeds", "0"])

        assert (code, asked) == (0, {"forbidden_library_v2": 90, "station_drill_v2": 40})


class TestOutcomesReached:
    """PathsTakenCounted と fuzz の結果が、シナリオの宣言した結末ごとに、その結末に至った人数を出すことを保証する。"""

    def test_each_declared_outcome_is_counted_and_unreached_ones_stay_zero(self) -> None:
        """rescued と stranded を宣言し、rescued の結末が 1 人ぶん決まると、rescued 1 人・stranded 0 人になる。死んだ結末はここに数えない。"""
        nouns = load_scenario(_MINE_VILLAGE_V2).design.nouns
        paths = PathsTakenCounted(declared_outcome_ids(nouns))
        rescued = DeclaredOutcome(nouns.outcome_of(OutcomeId("rescued")))

        paths.receive(
            (
                PersonOutcomeDecidedEvent(**new_event_stamp(), world=_WORLD, person=_HAL, outcome=rescued, at=_NOW),
                PersonOutcomeDecidedEvent(**new_event_stamp(), world=_WORLD, person=_IDA, outcome=Died(), at=_NOW),
            )
        )

        assert paths.outcomes() == {"rescued": 1, "stranded": 0}

    def test_seed_line_shows_people_per_outcome(self) -> None:
        """シードの行に、結末ごとの人数が outcomes= に続けて並ぶ。0 人の結末も省かない。"""
        result = _result(0, _taken(outcome=1))
        result.outcomes_reached = {"rescued": 1, "stranded": 0}

        assert " outcomes=rescued:1,stranded:0" in result.report()

    def test_summary_marks_outcomes_no_seed_reached(self) -> None:
        """まとめは結末ごとに全シードの人数を足し、どのシードでも 0 人の結末は「この結末は見ていない」と出す。"""
        first, second = _result(0, _taken()), _result(1, _taken())
        first.outcomes_reached = {"rescued": 0, "stranded": 3}
        second.outcomes_reached = {"rescued": 0, "stranded": 0}

        lines = summarize([first, second]).splitlines()

        assert "  結末 stranded: 3 人 (1 シードで至った)" in lines
        assert "  結末 rescued: 0 人 (この結末は見ていない)" in lines

    def test_forbidden_library_run_carries_every_declared_outcome(self) -> None:
        """禁書庫 v2 を 1 巡り回した結果は、宣言した結末 reached_study と lost_in_the_dark を 0 人で持つ。"""
        result = run_random_agents_in_game_world(
            _FORBIDDEN_LIBRARY_V2, seed=0, max_world_ticks=1, profile_path=_PROFILE
        )

        assert result.outcomes_reached == {"reached_study": 0, "lost_in_the_dark": 0}


class TestChainInTheGameWorldFuzz:
    """新しい世界の fuzz が、表に載ったシナリオでだけ 1 人に連鎖をたどらせ、でたらめな人では届かない結末に至ることを保証する。"""

    def test_only_mine_village_v2_has_a_chain_that_starts_at_round_40(self) -> None:
        """手順の人がいるのは廃坑の山村 v2 だけで、ハルが 40 巡りから連鎖をたどる。観測所 v2 と禁書庫 v2 には手順の人がいない。"""
        chain = chain_for(_MINE_VILLAGE_V2)

        assert (chain.persona, chain.from_round) == ("あなたはハル、", 40)
        assert (chain_for(_STATION_DRILL_V2), chain_for(_FORBIDDEN_LIBRARY_V2)) == (None, None)

    # 結末まで 28 巡り要り、巡りも人も減らせない。CI で 5〜11 秒かかる。
    @pytest.mark.timeout(20)
    def test_mine_village_v2_chain_lifts_haru_out_in_the_cage(self, monkeypatch) -> None:
        """廃坑の山村 v2 の手順を 0 巡りから始めると、シード 0 でハルが金庫・発電機・籠の連鎖をたどって籠を上げ、ハルが rescued、残りの 3 人が stranded になる。"""
        monkeypatch.setattr(fuzz, "CHAIN_FROM_ROUND_BY_SCENARIO", {"mine_village_v2": 0})

        result = run_random_agents_in_game_world(_MINE_VILLAGE_V2, seed=0, max_world_ticks=40, profile_path=_PROFILE)

        assert (result.failed, result.outcomes_reached) == (False, {"rescued": 1, "stranded": 3})

    def test_same_seed_gives_the_same_actions_with_the_chain(self, monkeypatch) -> None:
        """廃坑の山村 v2 の手順を 0 巡りから始め、シード 1 で 10 巡り 2 度回すと、手順の人を混ぜても行動の並びが同じになる。"""
        monkeypatch.setattr(fuzz, "CHAIN_FROM_ROUND_BY_SCENARIO", {"mine_village_v2": 0})
        first, second = (
            run_random_agents_in_game_world(_MINE_VILLAGE_V2, seed=1, max_world_ticks=10, profile_path=_PROFILE)
            for _ in range(2)
        )

        assert any(action.arguments.get("inner_thought") == "決めた手順をたどる" for action in first.actions)
        assert [action.describe() for action in first.actions] == [action.describe() for action in second.actions]
