"""CI の試験を、ファイル単位で、時間のそろった組に分ける。

files GROUP GROUPS   GROUPS 組に分けたうちの GROUP 組目 (1 から) のファイルを出す
record LOG...        CI の試験の job のログから、ファイルごとの時間の記録を書き直す
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
SECONDS_OF_TEST_FILES = ".ci_test_file_seconds.json"

# 短い試験は所要時間の一覧に出ない。読み込むだけでも時間はかかるので、どのファイルにも同じだけ足す。
_SECONDS_OF_ANY_FILE = 0.2
_DURATION = re.compile(r"\s(\d+\.\d+)s (setup|call|teardown)\s+((tests/\S+?\.py)::.*)")


def all_test_files(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in (root / "tests").rglob("test_*.py"))


def split_into_groups(files: Iterable[str], seconds: Mapping[str, float], groups: int) -> list[list[str]]:
    weights = {file: seconds.get(file, 0.0) + _SECONDS_OF_ANY_FILE for file in files}
    split: list[list[str]] = [[] for _ in range(groups)]
    totals = [0.0] * groups
    for file in sorted(weights, key=lambda file: (-weights[file], file)):
        lightest = totals.index(min(totals))
        split[lightest].append(file)
        totals[lightest] += weights[file]
    return [sorted(group) for group in split]


def seconds_in_logs(logs: Iterable[str]) -> dict[str, float]:
    measured: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for log in logs:
        for took, phase, test, file in _DURATION.findall(log):
            measured[file, test, phase].append(float(took))
    totals: dict[str, float] = defaultdict(float)
    for (file, _test, _phase), times in measured.items():
        totals[file] += sum(times) / len(times)
    return {file: round(totals[file], 1) for file in sorted(totals)}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    files = commands.add_parser("files")
    files.add_argument("group", type=int)
    files.add_argument("groups", type=int)
    record = commands.add_parser("record")
    record.add_argument("logs", nargs="+", type=Path)
    arguments = parser.parse_args(argv)

    recorded = _REPO_ROOT / SECONDS_OF_TEST_FILES
    if arguments.command == "files":
        if not 1 <= arguments.group <= arguments.groups:
            parser.error(f"group must be between 1 and {arguments.groups}")
        seconds = json.loads(recorded.read_text(encoding="utf-8"))
        print("\n".join(split_into_groups(all_test_files(_REPO_ROOT), seconds, arguments.groups)[arguments.group - 1]))
        return
    seconds = seconds_in_logs(log.read_text(encoding="utf-8", errors="replace") for log in arguments.logs)
    if not seconds:
        parser.error("no durations in the logs")
    recorded.write_text(json.dumps(seconds, indent=0) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
