from __future__ import annotations

import json
from pathlib import Path

import pytest
from scripts.ci_test_groups import SECONDS_OF_TEST_FILES, all_test_files, main, seconds_in_logs, split_into_groups

_REPO_ROOT = Path(__file__).resolve().parents[2]


class TestSplitIntoGroups:
    """試験のファイルが、漏れも重なりも無く、時間のそろった組に分かれることを保証する。"""

    @pytest.mark.parametrize("groups", [1, 3, 5])
    def test_every_test_file_of_the_repository_is_in_exactly_one_group(self, groups: int) -> None:
        """リポジトリの試験のファイルを今の時間の記録で分けると、どのファイルもどれか 1 つの組だけに入る。"""
        files = all_test_files(_REPO_ROOT)
        seconds = json.loads((_REPO_ROOT / SECONDS_OF_TEST_FILES).read_text(encoding="utf-8"))

        split = split_into_groups(files, seconds, groups)

        assert len(split) == groups
        assert sorted(file for group in split for file in group) == files

    def test_long_files_are_spread_so_that_the_groups_take_about_the_same_time(self) -> None:
        """30・20・10・10・10 秒の 5 つを 2 組に分けると、どちらも 40 秒になる。"""
        seconds = {"tests/a.py": 30.0, "tests/b.py": 20.0, "tests/c.py": 10.0, "tests/d.py": 10.0, "tests/e.py": 10.0}

        split = split_into_groups(sorted(seconds), seconds, 2)

        assert [sum(seconds[file] for file in group) for group in split] == [40.0, 40.0]

    def test_files_without_a_record_are_spread_over_the_groups(self) -> None:
        """時間の記録が無い 6 つを 3 組に分けると、2 つずつになる。"""
        split = split_into_groups([f"tests/new_{i}.py" for i in range(6)], {}, 3)

        assert [len(group) for group in split] == [2, 2, 2]


class TestAllTestFiles:
    """組に分けるファイルが、pytest が集めるファイルと同じであることを保証する。"""

    def test_nested_test_files_are_listed_and_helpers_are_not(self, tmp_path: Path) -> None:
        """tests の下の test_*.py は深いフォルダのものも挙がり、conftest.py と部品のファイルは挙がらない。"""
        for name in ("test_top.py", "conftest.py", "deep/er/test_bottom.py", "deep/helper.py"):
            path = tmp_path / "tests" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        assert all_test_files(tmp_path) == ["tests/deep/er/test_bottom.py", "tests/test_top.py"]

    def test_pytest_is_configured_to_collect_the_same_names(self) -> None:
        """pytest.ini の集める場所と名前は tests の test_*.py。ここを変えると、組に入らず CI で走らない試験が出る。"""
        settings = (_REPO_ROOT / "pytest.ini").read_text(encoding="utf-8").splitlines()

        assert "testpaths = tests" in settings
        assert "python_files = test_*.py" in settings


_LOG_OF_ONE_JOB = """\
2026-12-21T01:00:00.1234567Z ============================= slowest durations =============================
2026-12-21T01:00:00.1234567Z 6.00s setup    tests/a/test_long.py::TestRun::test_first
2026-12-21T01:00:00.1234567Z 2.00s call     tests/a/test_long.py::TestRun::test_first
2026-12-21T01:00:00.1234567Z 1.50s call     tests/a/test_long.py::test_second[case 1]
2026-12-21T01:00:00.1234567Z 0.50s teardown tests/b/test_short.py::test_only
2026-12-21T01:00:00.1234567Z [gw0] [100%] PASSED tests/b/test_short.py::test_only
"""


class TestSecondsInLogs:
    """CI のログから、試験のファイルごとの所要時間を読めることを保証する。"""

    def test_setup_call_and_teardown_are_added_up_per_file(self) -> None:
        """準備・本体・後始末の時間をファイルごとに足し、所要時間でない行は数えない。"""
        assert seconds_in_logs([_LOG_OF_ONE_JOB]) == {"tests/a/test_long.py": 9.5, "tests/b/test_short.py": 0.5}

    def test_same_test_in_several_runs_is_averaged(self) -> None:
        """2 回の run のログに同じ試験があると、足さずに平均する。"""
        slower = "x 4.00s call     tests/a/test_long.py::TestRun::test_first\n"
        faster = "x 2.00s call     tests/a/test_long.py::TestRun::test_first\n"

        assert seconds_in_logs([slower, faster]) == {"tests/a/test_long.py": 3.0}

    def test_record_command_refuses_logs_without_durations(self, tmp_path: Path) -> None:
        """所要時間の行が 1 つも無いログを渡すと、記録を書き換えずに止まる。"""
        log = tmp_path / "job.log"
        log.write_text("no durations here\n", encoding="utf-8")
        before = (_REPO_ROOT / SECONDS_OF_TEST_FILES).read_bytes()

        with pytest.raises(SystemExit):
            main(["record", str(log)])

        assert (_REPO_ROOT / SECONDS_OF_TEST_FILES).read_bytes() == before


def test_files_command_prints_the_files_of_the_group(capsys: pytest.CaptureFixture[str]) -> None:
    """files 1 3 は、3 組に分けた 1 組目のファイルを 1 行に 1 つ、時間のかかる順に出す。"""
    main(["files", "1", "3"])

    printed = capsys.readouterr().out.splitlines()
    seconds = json.loads((_REPO_ROOT / SECONDS_OF_TEST_FILES).read_text(encoding="utf-8"))
    assert printed == split_into_groups(all_test_files(_REPO_ROOT), seconds, 3)[0]
    assert [seconds.get(file, 0.0) for file in printed] == sorted(
        (seconds.get(file, 0.0) for file in printed), reverse=True
    )
