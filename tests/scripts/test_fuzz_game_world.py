from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

import scripts.fuzz_scenario_with_random_agents as fuzz  # noqa: E402
from scripts.fuzz_scenario_with_random_agents import (  # noqa: E402
    game_world_identifiers,
    main,
    run_random_agents_in_game_world,
)

from ai_rpg_world.being.application.action_tools import ActionTools  # noqa: E402
from ai_rpg_world.being.application.choose_action import ActionChoosingCallFailed, ActionChoosingReply  # noqa: E402
from ai_rpg_world.being.contract import Description, Orientation  # noqa: E402
from ai_rpg_world.being.domain.working_memory import Section, WorkingMemory  # noqa: E402
from ai_rpg_world.experiment.infrastructure import random_action_choosing  # noqa: E402
from ai_rpg_world.experiment.infrastructure.choice_results import ChoiceResultsWritten  # noqa: E402
from ai_rpg_world.experiment.infrastructure.choice_results_watched import (  # noqa: E402
    ChoiceResultsWatched,
    ChosenAction,
)
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCallContext  # noqa: E402
from ai_rpg_world.experiment.infrastructure.llm_call_capture import LlmCallCapture  # noqa: E402
from ai_rpg_world.experiment.infrastructure.private_briefings_watched import PrivateBriefingsWatched  # noqa: E402
from ai_rpg_world.experiment.infrastructure.standing_guidance_watched import (  # noqa: E402
    StandingGuidanceWatched,
    sections_pointed_but_absent,
)
from ai_rpg_world.game_world.domain.declaration.choice_descriptions import ChoiceDescriptions  # noqa: E402
from ai_rpg_world.game_world.domain.people.people_seen_by import PeopleSeenBy  # noqa: E402
from ai_rpg_world.game_world.domain.value_object import PersonId  # noqa: E402
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario  # noqa: E402

_MINE_VILLAGE_V2 = _REPO_ROOT / "data" / "scenarios" / "mine_village_v2.yaml"
_PROFILE = _REPO_ROOT / "data" / "experiment_profiles" / "smoke_stub_game_world.json"


def _fuzz(seed: int = 0, ticks: int = 3) -> Any:
    return run_random_agents_in_game_world(_MINE_VILLAGE_V2, seed=seed, max_world_ticks=ticks, profile_path=_PROFILE)


_STATION_DRILL_V2 = _REPO_ROOT / "data" / "scenarios" / "station_drill_v2.yaml"
_FORBIDDEN_LIBRARY_V2 = _REPO_ROOT / "data" / "scenarios" / "forbidden_library_v2.yaml"
_ACTIONS_OF_ONE_ROUND = """
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from tests.support.litellm_stand_in import put_litellm_stand_in

put_litellm_stand_in()

from scripts.fuzz_scenario_with_random_agents import run_random_agents_in_game_world

result = run_random_agents_in_game_world(
    Path(sys.argv[1]), seed=0, max_world_ticks=1, profile_path=Path(sys.argv[2])
)
print(json.dumps([action.describe() for action in result.actions], ensure_ascii=False))
"""


def _actions_under_hash_seeds(*hash_seeds: str) -> list[list[str]]:
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", _ACTIONS_OF_ONE_ROUND, str(_STATION_DRILL_V2), str(_PROFILE)],
            cwd=_REPO_ROOT,
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        for hash_seed in hash_seeds
    ]
    outputs = [run.communicate()[0] for run in runs]
    assert all(run.returncode == 0 for run in runs)
    return [json.loads(output.strip().splitlines()[-1]) for output in outputs]


class TestFuzzActionsIgnoreStringHashing:
    """fuzz の行動の並びが、文字列のハッシュの種 (PYTHONHASHSEED) に依らず、シードだけで決まることを保証する (#2520)。"""

    def test_station_drill_v2_gives_the_same_actions_under_two_hash_seeds(self) -> None:
        """観測所 v2 をシード 0 で 1 巡り回すと、PYTHONHASHSEED を 1 と 2 にした 2 つの Python で、行動の並びが同じになる。"""
        first, second = _actions_under_hash_seeds("1", "2")

        assert first
        assert first == second


def _describe_every_tool_as(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    definitions = ActionTools.definitions

    def described(self: ActionTools) -> tuple[dict[str, Any], ...]:
        return tuple({**tool, "function": {**tool["function"], "description": text}} for tool in definitions(self))

    monkeypatch.setattr(ActionTools, "definitions", described)


class TestFuzzInTheGameWorld:
    """fuzz が、新しい世界の profile のとき、でたらめなスタブで廃坑の山村 v2 を回し、例外と漏れを見つけることを保証する。"""

    def test_same_seed_gives_the_same_actions(self) -> None:
        """シード 0 で 2 回回すと、travel_to を含めて、行動の並びが同じになる。"""
        first, second = _fuzz(seed=0), _fuzz(seed=0)

        assert [a.describe() for a in first.actions] == [a.describe() for a in second.actions]
        assert any(a.tool == "travel_to" for a in first.actions)

    def test_mine_village_v2_travels_to_places_read_from_the_real_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """廃坑の山村 v2 をシード 0 で 3 巡り回すと、本物のプロンプトの接続先から寄せる行き先が読め、寄せる行き先があるときの travel_to はどれもその中へ向かう。"""
        leaned: list[tuple[tuple[str, ...], dict[str, Any] | None]] = []
        original = random_action_choosing.choose_random_call

        def recording(rng: Any, user_text: str, tools: Any, lean_to: Any = ()) -> dict[str, Any] | None:
            call = original(rng, user_text, tools, lean_to)
            leaned.append((tuple(lean_to), call))
            return call

        monkeypatch.setattr(random_action_choosing, "choose_random_call", recording)

        _fuzz(seed=0)

        travels = [(places, call) for places, call in leaned if places and call and call["name"] == "travel_to"]
        assert travels
        assert all(call["arguments"]["destination"] in places for places, call in travels)

    @pytest.mark.parametrize(
        ("scenario", "explores"),
        [(_MINE_VILLAGE_V2, True), (_STATION_DRILL_V2, False), (_FORBIDDEN_LIBRARY_V2, False)],
    )
    def test_only_the_scenarios_in_the_table_lean_to_places_not_yet_visited(
        self, scenario: Path, explores: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """廃坑の山村 v2 の fuzz は、でたらめな人を、まだ訪れていない行き先へ寄せて作り、観測所 v2 と禁書庫 v2 は寄せずに作る。"""
        made: list[bool] = []
        original = random_action_choosing.RandomActionChoosing.__init__

        def recording(self: Any, seed: int, *, explores: bool) -> None:
            made.append(explores)
            original(self, seed, explores=explores)

        monkeypatch.setattr(random_action_choosing.RandomActionChoosing, "__init__", recording)

        run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert made == [explores]

    def test_clean_run_reaches_the_round_limit_without_findings(self) -> None:
        """シード 0 で 3 巡り回すと、3 tick まで進み、見つけたものは無い。"""
        result = _fuzz()

        assert (result.reached_tick, result.findings) == (3, [])

    def test_scenario_identifier_in_the_prompt_is_found_as_a_leak(self, tmp_path: Path) -> None:
        """世界の締めの文にシナリオの ID (lift_key) が混ざると、その行を leak として見つける。"""
        shutil.copytree(_REPO_ROOT / "data" / "scenarios" / "common", tmp_path / "common")
        common = tmp_path / "common" / "ja_default.yaml"
        common.write_text(
            common.read_text(encoding="utf-8").replace(
                "  closing: 利用可能なツールから、次に取るべき 1 つの行動だけを選んでください。",
                "  closing: lift_key を取りに行ってください。",
            ),
            encoding="utf-8",
        )
        scenario = tmp_path / "mine_village_v2.yaml"
        shutil.copy(_MINE_VILLAGE_V2, scenario)

        result = run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert {f.kind for f in result.findings} == {"leak"}
        assert any("lift_key" in f.detail for f in result.findings)

    def test_choosing_that_raised_stops_the_run_and_is_found_as_an_exception(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """行動を選ぶ途中で LLM の呼び出しの失敗でない例外が出ると、選べなかったターンとして飲まれずに run が止まり、exception として見つける。"""

        def broken(*_: Any, **__: Any) -> ActionChoosingReply:
            raise KeyError("candidate table changed shape")

        monkeypatch.setattr(random_action_choosing, "choose_random_call", broken)

        result = _fuzz(ticks=1)

        assert {f.kind for f in result.findings} == {"exception"}
        assert "candidate table changed shape" in result.findings[0].detail

    def test_scenario_identifier_only_in_a_tool_description_is_found_as_a_leak(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """送る文には出ず、ツールの説明にだけシナリオの ID (lift_key) が混ざっても、leak として見つける。"""
        _describe_every_tool_as(monkeypatch, "lift_key を使う。")

        assert [(f.kind, f.detail) for f in _fuzz(ticks=1).findings] == [("leak", "lift_key を使う。")]

    def test_candidate_row_the_stub_cannot_read_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """候補表に、でたらめなスタブが読み戻せない書き方の行が混ざると、unreadable_candidates としてその行を 1 回だけ出す。"""
        candidate_table = ActionTools.candidate_table

        def with_a_broken_row(self: ActionTools) -> Description | None:
            table = candidate_table(self)
            assert table is not None
            return replace(table, text=f"つるはし → 拾う\n{table.text}")

        monkeypatch.setattr(ActionTools, "candidate_table", with_a_broken_row)

        findings = _fuzz(ticks=1).findings

        assert [(f.kind, f.detail) for f in findings] == [("unreadable_candidates", "つるはし → 拾う")]

    def test_error_log_during_the_run_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """run を止めずに ERROR ログだけを出す不具合があると、logged_error としてログの文を出す。"""
        choose = random_action_choosing.choose_random_call

        def logging_an_error(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
            logging.getLogger("fuzz_test").error("could not keep the candidate")
            return choose(*args, **kwargs)

        monkeypatch.setattr(random_action_choosing, "choose_random_call", logging_an_error)

        findings = _fuzz(ticks=1).findings

        assert {(f.kind, f.detail) for f in findings} == {("logged_error", "fuzz_test: could not keep the candidate")}

    def test_failed_choosing_call_is_found_though_the_run_goes_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """行動を選ぶ LLM の呼び出しが失敗し続けると、run は巡りの上限まで進み、失敗の理由を swallowed_exception として出す。"""

        def failing(*_: Any, **__: Any) -> dict[str, Any] | None:
            raise ActionChoosingCallFailed("no reply from the model")

        monkeypatch.setattr(random_action_choosing, "choose_random_call", failing)

        result = _fuzz(ticks=1)

        assert result.reached_tick == 1
        assert {f.kind for f in result.findings} == {"swallowed_exception"}
        assert all("no reply from the model" in f.detail for f in result.findings)

    def test_identifiers_come_from_the_nouns_and_the_item_specs(self) -> None:
        """廃坑の山村 v2 の識別子に、場所 (north_shaft_head) と品物 (lift_key) が入り、下線の無い名前は入らない。"""
        identifiers = game_world_identifiers(_MINE_VILLAGE_V2)

        assert {"north_shaft_head", "lift_key"} <= identifiers
        assert all("_" in i for i in identifiers)

    def test_main_uses_the_game_world_when_the_profile_says_so(self, capsys: pytest.CaptureFixture[str]) -> None:
        """--profile に新しい世界の profile を渡すと、新しい世界で回し、0 で終わる。"""
        code = main(["--scenario", str(_MINE_VILLAGE_V2), "--seeds", "0", "--ticks", "1", "--profile", str(_PROFILE)])

        assert code == 0
        assert "OK   mine_village_v2 seed=0 ticks=1 reached=1" in capsys.readouterr().out

    def test_actions_name_who_acted(self) -> None:
        """行動の記録には、動いた人の名前が出る (P0 ではない)。"""
        result = _fuzz(ticks=1)

        assert {a.who for a in result.actions} == {"ハル", "ミオ", "ゲン", "サヨ"}
        assert all(" P0 " not in a.describe() for a in result.actions)


_SURVIVAL_ISLAND_V5 = _REPO_ROOT / "data" / "scenarios" / "survival_island_v5_coop.yaml"


def _everyone_starts_together(tmp_path: Path, scenario: Path) -> Path:
    shutil.copytree(scenario.parent / "common", tmp_path / "common")
    before, characters = scenario.read_text(encoding="utf-8").split("\ncharacters:\n")
    spots = re.findall(r"(?m)^    spawn_spot: .+$", characters)
    together = tmp_path / scenario.name
    together.write_text(
        before + "\ncharacters:\n" + re.sub(r"(?m)^    spawn_spot: .+$", spots[0], characters), encoding="utf-8"
    )
    return together


class TestFuzzFindsNamesOfStrangers:
    """fuzz が、名前を知らない相手の名前が実際に送るプロンプトのどこかに出たら見つけることを保証する (#2680)。"""

    @pytest.mark.parametrize("source", [_MINE_VILLAGE_V2, _SURVIVAL_ISLAND_V5])
    def test_strangers_in_the_same_place_are_never_named(self, tmp_path: Path, source: Path) -> None:
        """初対面の人のいるシナリオを、全員を同じ場所から始めて 6 巡り回しても、名前を知らない相手の名前はどこにも出ない。その相手は見た目で出ている。"""
        scenario = _everyone_starts_together(tmp_path, source)

        result = run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=6, profile_path=_PROFILE)

        assert result.findings == []
        assert result.strangers_seen > 0

    def test_name_shown_for_a_stranger_is_found_with_who_read_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """人の見せ方を、知っているかを見ずに名前を出す形に壊すと、stranger_name として、読んだ人の名前つきで見つける。"""
        monkeypatch.setattr(PeopleSeenBy, "_visible_name_of", lambda self, person: self.register.name_of(person))

        result = run_random_agents_in_game_world(_SURVIVAL_ISLAND_V5, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert {f.kind for f in result.findings} == {"stranger_name"}
        assert {f.detail.split(":")[0] for f in result.findings} == {"エイダ", "ノア", "リオ", "カイ"}

    def test_name_shown_only_in_tool_definitions_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """送る文には出ず、ツールの説明にだけリオの名前を足すと、リオを知らない 3 人が読んだものとして見つける。"""
        _describe_every_tool_as(monkeypatch, "リオと話せる。")

        result = run_random_agents_in_game_world(_SURVIVAL_ISLAND_V5, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert {(f.kind, f.detail) for f in result.findings} == {
            ("stranger_name", f"{reader}: リオと話せる。") for reader in ("エイダ", "ノア", "カイ")
        }

    def test_names_learned_during_the_run_are_not_found(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """初対面の 4 人が同じ場所で名乗り合うと、2 巡り目には互いの名前が文に出るが、知ったあとなので見つけたものにしない。"""
        shown: list[str] = []

        def introduce(rng: Any, user_text: str, tools: Any, lean_to: Any = ()) -> dict[str, Any]:
            shown.append(user_text)
            return {"name": "introduce_self", "arguments": {}}

        monkeypatch.setattr(random_action_choosing, "choose_random_call", introduce)
        scenario = _everyone_starts_together(tmp_path, _SURVIVAL_ISLAND_V5)

        result = run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=2, profile_path=_PROFILE)

        assert all(sum(name in text for name in ("エイダ", "ノア", "リオ", "カイ")) >= 3 for text in shown[-4:])
        assert result.findings == []

    def test_world_with_name_tags_is_reported_as_not_watched(self, tmp_path: Path) -> None:
        """名札のある世界では、初対面の相手の名前が文に出ても見つけたものにせず、まとめに、見ていないと出る。"""
        scenario = _everyone_starts_together(tmp_path, _SURVIVAL_ISLAND_V5)
        common = tmp_path / "common" / "ja_default.yaml"
        common.write_text(
            common.read_text(encoding="utf-8").replace("name_tags: false", "name_tags: true"), encoding="utf-8"
        )

        result = run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert result.findings == []
        assert "知らない名前の漏れ: 名札のある世界なので見ていない" in fuzz.summarize([result])

    def test_summary_says_when_no_stranger_was_in_sight(self) -> None:
        """名前を知らない人のいたターンが 0 のとき、まとめに、漏れを見ていないと出る。"""
        assert "名前を知らない人がいたターン: 0 回 (知らない名前の漏れは見ていない)" in fuzz.summarize([_fuzz(ticks=1)])


def _found(result: Any) -> set[tuple[str, str]]:
    return {(f.kind, f.detail) for f in result.findings}


_EVERYONE_IN_THE_MINE = ("ハル", "ミオ", "ゲン", "サヨ")
_WAIT = {"function": {"name": "wait", "description": ""}}
_SPEAK = {"function": {"name": "speak", "description": ""}}


class TestFuzzFindsBrokenPromptRules:
    """fuzz が、指した節が無いこと、案内が人や時で変わること、一部の人だけに渡す文がほかの人に出ることを見つけるのを保証する (#2688)。"""

    @pytest.mark.parametrize(
        ("told", "pointing"),
        [
            ("操作は【選べる操作】に並んだもの", "操作は【持ち場】に並んだもの"),
            ("※ 行き先・人・品物・物は、【現在地と周囲】", "※ 行き先・人・品物・物は、【持ち場】"),
            ("観測（世界から届いた事象）と", "【持ち場】と"),
            ("次に取るべき 1 つの行動", "【持ち場】で取るべき 1 つの行動"),
        ],
    )
    def test_section_pointed_by_the_guidance_but_absent_is_found(
        self, tmp_path: Path, told: str, pointing: str
    ) -> None:
        """案内の決まりの文か、毎ターン添える決まった文 (候補表の注、直近の出来事の前置き、締めの一文) が、送る文に無い【持ち場】を指すと、読んだ人ごとに見つける。文の途中に【持ち場】と書いてあるだけでは、節があるとみなさない。"""
        shutil.copytree(_REPO_ROOT / "data" / "scenarios" / "common", tmp_path / "common")
        common = tmp_path / "common" / "ja_default.yaml"
        text = common.read_text(encoding="utf-8")
        assert told in text
        common.write_text(text.replace(told, pointing), encoding="utf-8")
        scenario = tmp_path / "mine_village_v2.yaml"
        shutil.copy(_MINE_VILLAGE_V2, scenario)

        result = run_random_agents_in_game_world(scenario, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        assert _found(result) == {("section_missing", f"{name}: 【持ち場】") for name in _EVERYONE_IN_THE_MINE}

    @pytest.mark.parametrize(
        ("line", "absent"), [("【持ち場】は、当番の人だけが使う。", ["持ち場"]), ("【持ち場】", [])]
    )
    def test_only_a_line_of_its_own_is_a_section(self, line: str, absent: list[str]) -> None:
        """見出しだけの行があるときに節があるとみなし、行の先頭でも文が続くものは、節を指しているだけとみなす。"""
        assert sections_pointed_but_absent("【持ち場】を見る。", f"前の行\n{line}\n次の行", []) == absent

    def test_section_pointed_only_by_a_tool_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """ツールの説明だけが、送る文に無い【持ち場】を指しても見つける。"""
        _describe_every_tool_as(monkeypatch, "【現在地と周囲】と【持ち場】を見る。")

        assert _found(_fuzz(ticks=1)) == {("section_missing", f"{name}: 【持ち場】") for name in _EVERYONE_IN_THE_MINE}

    def test_guidance_that_changes_by_person_and_by_turn_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """案内の作法に呼び出しごとの数が入ると、先頭がほかの人と違うことと、同じ人の中で変わったことを、違う行を添えて、人ごとに 1 回ずつ見つける。"""
        sections = WorkingMemory.system_sections
        calls: list[None] = []

        def numbered(orientation: Orientation, conduct: str, imposed_goal: str | None) -> tuple[Section, ...]:
            calls.append(None)
            return sections(orientation, f"残り {len(calls)} 回\n{conduct}", imposed_goal)

        monkeypatch.setattr(WorkingMemory, "system_sections", staticmethod(numbered))

        found = _found(_fuzz(ticks=3))

        assert {kind for kind, _ in found} == {"guidance_changed"}
        for how in ("案内の先頭が、ほかの人と違う", "システムプロンプトが途中で変わった"):
            told = [detail for _, detail in found if detail.startswith(f"サヨ: {how}")]
            assert len(told) == 1 and re.search(r": 「残り \d+ 回」と「残り \d+ 回」$", told[0])

    def test_persona_and_goal_may_differ_by_person_but_not_by_turn(self) -> None:
        """人柄より後ろは人によって違ってよい。同じ人の中で変わったら見つける。人柄の節が無ければ、見られないと言う。"""
        watched = StandingGuidanceWatched()
        head = "案内\n\n【ペルソナ】\n"

        assert list(watched.changes_in("ハル", head + "ハル", [])) == []
        assert list(watched.changes_in("ミオ", head + "ミオ", [])) == []
        assert list(watched.changes_in("ハル", head + "ハル\n足した行", [])) == [
            "システムプロンプトが途中で変わった: 「(行が無い)」と「足した行」"
        ]
        assert ["見られない" in how for how in watched.changes_in("ゲン", "案内", [])] == [True]

    @pytest.mark.parametrize(
        ("changed", "named"),
        [
            ([{"function": {"name": "wait", "description": "待つ"}}, _SPEAK], "wait"),
            ([_SPEAK, _WAIT], "speak"),
            ([_WAIT], "(ツールが減った)"),
            ([_WAIT, _SPEAK, {"function": {"name": "vote"}}], "vote"),
            ([{"function": {"description": "", "name": "wait"}}, _SPEAK], "wait"),
        ],
    )
    @pytest.mark.parametrize("reader", ["ハル", "ミオ"])
    def test_tool_definitions_that_differ_are_found(
        self, reader: str, changed: list[dict[str, Any]], named: str
    ) -> None:
        """ツールの説明、並び、数、欄の順のどれが変わっても、同じ人の次のターンでもほかの人でも、最初に違うツールの名前を添えて 1 回だけ見つける。同じ定義なら見つけない。"""
        watched = StandingGuidanceWatched()
        system = "案内\n\n【ペルソナ】\n人"

        for same in ("ハル", "ミオ"):
            assert list(watched.changes_in(same, system, [_WAIT, _SPEAK])) == []
        found = [how for _ in range(2) for how in watched.changes_in(reader, system, changed)]

        assert found == [f"ツールの定義が、ほかの人か前のターンと違う: {named}"]

    def test_tool_definitions_of_a_run_are_watched(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """run の中で、ツールの説明に呼び出しごとの数が入ると見つける。"""
        calls: list[None] = []

        def numbered(self: ChoiceDescriptions, *rest: Any) -> str:
            calls.append(None)
            return f"残り {len(calls)} 回"

        monkeypatch.setattr(ChoiceDescriptions, "description_of", numbered)

        assert _found(_fuzz(ticks=1)) == {
            ("guidance_changed", f"{name}: ツールの定義が、ほかの人か前のターンと違う: travel_to")
            for name in _EVERYONE_IN_THE_MINE[1:]
        }

    def test_briefing_of_one_person_shown_to_the_others_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """観測所で、クゼだけに渡した文が全員のツールの説明に出ると、クゼのほかの 7 人が読んだものとして見つける。"""
        secret = "あなたがインポスターである。相方はジンで、相方を除く全員はクルーで、二人の正体を知らない。"
        _describe_every_tool_as(monkeypatch, secret)

        result = run_random_agents_in_game_world(_STATION_DRILL_V2, seed=0, max_world_ticks=1, profile_path=_PROFILE)

        partner = "相方はジンで、相方を除く全員はクルーで、二人の正体を知らない"
        assert {detail.split(":")[0] for kind, detail in _found(result) if detail.endswith(partner)} == {
            *("モリ", "セナ", "アオイ", "ハギ", "ユラ", "ジン", "サキ")
        }
        assert {kind for kind, _ in _found(result)} == {"private_briefing"}
        # 「あなたがインポスターである」はジンにも渡した文なので、ジンには漏れではない
        assert not any(detail == "ジン: あなたがインポスターである" for _, detail in _found(result))

    def test_summary_says_when_everyone_was_told_the_same(self) -> None:
        """全員に同じことを渡すシナリオでは、一部の人だけに渡す文が無いと、まとめに出る。廃坑の山村には有るので出ない。"""
        result = _fuzz(ticks=1)
        nothing_private = replace(result, no_private_briefings=True)

        assert "一部の人だけに渡す文: シナリオに無い" in fuzz.summarize([nothing_private])
        assert "一部の人だけに渡す文" not in fuzz.summarize([result])

    def test_scenario_that_tells_everyone_the_same_has_nothing_to_watch(self, tmp_path: Path) -> None:
        """禁書庫の 2 人に同じ known_facts と目的を渡すと、見る文が無いことになる。元のシナリオには有る。"""
        shutil.copytree(_REPO_ROOT / "data" / "scenarios" / "common", tmp_path / "common")
        source = yaml.safe_load(_FORBIDDEN_LIBRARY_V2.read_text(encoding="utf-8"))
        for character in source["characters"].values():
            character.update(known_facts="同じ事実。", objective="同じ目的。")
        same = tmp_path / "same.yaml"
        same.write_text(yaml.safe_dump(source, allow_unicode=True, sort_keys=False), encoding="utf-8")

        assert PrivateBriefingsWatched(load_scenario(same)).watches_nothing
        assert not PrivateBriefingsWatched(load_scenario(_FORBIDDEN_LIBRARY_V2)).watches_nothing


class TestFuzzFindsChoicesWithoutAResult:
    """fuzz が、選んだ行動がどうなったかの結果が残らなかったら見つけることを保証する (#2680)。"""

    def _findings(self) -> set[tuple[str, str]]:
        found = {(f.kind, f.detail) for f in _fuzz(ticks=2).findings}
        assert found
        return found

    def test_every_choice_of_a_clean_run_is_checked(self) -> None:
        """問題の無い run では何も見つけず、選んだ行動の数だけ照らしたことが、まとめに出る。"""
        result = _fuzz(ticks=2)

        assert result.findings == [] and result.choices_checked == len(result.actions) > 0
        assert f"結果が残ったかを見た行動: {len(result.actions)} 件" in fuzz.summarize([result])

    @pytest.mark.parametrize(
        ("dropped", "expected"),
        [({1}, ["の結果が無いまま、次の行動を選んだ"]), ({2}, ["の結果が無い"]), ({1, 2}, ["の結果が無い"] * 2)],
    )
    def test_result_dropped_on_the_way_is_found(
        self, monkeypatch: pytest.MonkeyPatch, dropped: set[int], expected: list[str]
    ) -> None:
        """2 巡りで 2 回選ぶハルの、1 回目、2 回目、両方の結果がどこにも渡らないと、その回の行動だけを見つける。"""
        handed = ChoiceResultsWritten.handed_to_world
        turns: list[PersonId] = []

        def dropping(self: ChoiceResultsWritten, who: PersonId, *rest: Any) -> None:
            turns.append(who)
            if who != PersonId("haru") or turns.count(who) not in dropped:
                handed(self, who, *rest)

        monkeypatch.setattr(ChoiceResultsWritten, "handed_to_world", dropping)

        result = _fuzz(ticks=2)

        assert turns.count(PersonId("haru")) == 2
        assert [f.kind for f in result.findings] == ["lost_result"] * len(expected)
        assert all(re.fullmatch(rf"ハル の [a-z_]+ {end}", f.detail) for f, end in zip(result.findings, expected))

    def test_calls_missing_from_the_record_are_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """呼び出しの記録ごと抜けると、選んだ行動の数と記録の数が違うこととして見つける。"""
        monkeypatch.setattr(LlmCallCapture, "capture", lambda self: None)

        [(kind, detail)] = self._findings()

        assert kind == "lost_result" and re.fullmatch(r"選んだ行動は \d+ 件、呼び出しの記録にあるのは 0 件", detail)

    def test_result_told_twice_is_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """1 つの行動に結果が 2 つ残ると見つける。"""
        record = LlmCallCapture.record_choice_result

        def twice(self: LlmCallCapture, *rest: Any) -> None:
            record(self, *rest)
            record(self, *rest)

        monkeypatch.setattr(LlmCallCapture, "record_choice_result", twice)

        assert all(kind == "lost_result" and detail.endswith("の結果が 2 つある") for kind, detail in self._findings())

    def test_result_of_another_tool_or_call_is_found(self) -> None:
        """違う道具の結果が付いた行動と、呼び出しの記録が無い結果を見つける。"""
        watched = ChoiceResultsWatched()
        context = PromptDatasetCallContext(
            llm_call_id="a",
            run_id="",
            world_id=None,
            being_id="ada",
            player_id=1,
            persona_id="ada",
            character_name="エイダ",
            turn_index=1,
            world_tick=3,
            phase="choose_action",
        )
        watched.record_call(context=context, output={"tool": "speak"})
        for call_id in ("a", "b"):
            watched.record_turn_result(
                llm_call_id=call_id, world_tick=3, result={"outcome": "DONE", "tool": "travel_to"}
            )

        found = watched.without_result([ChosenAction(3, "エイダ", "speak")])

        assert [(one.world_tick, one.detail) for one in found] == [
            (3, "エイダ の speak に、travel_to の結果が付いた"),
            (3, "呼び出しの記録が無い結果がある"),
        ]


def _fake_runs(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    calls: list[Path] = []

    def run(scenario: Path, *, seed: int, max_world_ticks: int, **_: Any) -> Any:
        calls.append(scenario)
        return fuzz.FuzzResult(scenario=scenario.stem, seed=seed, max_world_ticks=max_world_ticks)

    monkeypatch.setattr(fuzz, "run_random_agents_in_game_world", run)
    return calls


class TestFuzzRefusesWhatTheGameWorldCannotPlay:
    """fuzz が、YAML のシナリオを既定の profile で回し、古い世界のシナリオや profile を渡されたら回さずに止まることを保証する。"""

    def test_make_without_scenario_runs_mine_village_v2_without_a_profile(self) -> None:
        """make fuzz-scenario を SCENARIO も FUZZ_PROFILE も付けずに呼ぶと、廃坑の山村 v2 の YAML を --profile 無しで渡す。"""
        outside = {"SCENARIO", "FUZZ_SCENARIO", "FUZZ_PROFILE", "MAKEFLAGS", "MAKELEVEL", "MFLAGS"}
        env = {k: v for k, v in os.environ.items() if k not in outside}
        command = subprocess.run(
            ["make", "-n", "fuzz-scenario"], cwd=_REPO_ROOT, env=env, capture_output=True, text=True, check=True
        ).stdout

        assert "--scenario data/scenarios/mine_village_v2.yaml" in command
        assert "--profile" not in command

    def test_yaml_scenario_without_profile_runs_in_the_game_world(self, capsys: pytest.CaptureFixture[str]) -> None:
        """YAML のシナリオを --profile 無しで渡すと、回して 0 で終わる。"""
        code = main(["--scenario", str(_MINE_VILLAGE_V2), "--seeds", "0", "--ticks", "1"])

        assert code == 0
        assert "OK   mine_village_v2 seed=0 ticks=1 reached=1" in capsys.readouterr().out

    def test_yaml_scenario_with_an_old_world_profile_stops_and_says_how_to_fix(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """ "world" の無い profile (古い世界のもの) を渡すと、回さずに終了コード 2 で止まり、FUZZ_PROFILE を外すよう言う。"""
        old_profile = tmp_path / "old.json"
        old_profile.write_text(json.dumps({"runtime_config": {"LLM_CLIENT": "stub"}}), encoding="utf-8")

        with pytest.raises(SystemExit) as stopped:
            main(["--scenario", str(_MINE_VILLAGE_V2), "--seeds", "0", "--ticks", "1", "--profile", str(old_profile)])

        captured = capsys.readouterr()
        assert stopped.value.code == 2
        assert "FUZZ_PROFILE (--profile) を外す" in captured.err
        assert captured.out == ""

    def test_json_scenario_stops_before_any_scenario_runs(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """YAML、JSON の順にシナリオを渡すと、JSON は回せないと言い、前の YAML も 1 シードも回さずに終了コード 2 で止まる。"""
        json_scenario = tmp_path / "old_village.json"
        json_scenario.write_text("{}", encoding="utf-8")
        calls = _fake_runs(monkeypatch)

        with pytest.raises(SystemExit) as stopped:
            main(
                [
                    "--scenario",
                    str(_MINE_VILLAGE_V2),
                    "--scenario",
                    str(json_scenario),
                    "--seeds",
                    "0",
                    "--ticks",
                    "1",
                ]
            )

        captured = capsys.readouterr()
        assert (stopped.value.code, calls, captured.out) == (2, [], "")
        assert "old_village.json は YAML ではありません" in captured.err
