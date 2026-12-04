import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

APPLY_IN_ORDER = """    /\\ ready' = Tail(ready)
    /\\ IF Head(ready).kind = "backstory"
       THEN ApplyBackstory(Head(ready)) /\\ UNCHANGED <<episodes, writtenUntil>>
       ELSE ApplyEpisodes(Head(ready)) /\\ UNCHANGED <<mem, recentFrom, awaitedUntil, latestBackstory>>
"""
APPLY_ANY = """    /\\ \\E i \\in 1..Len(ready) :
       /\\ ready' = SubSeq(ready, 1, i - 1) \\o SubSeq(ready, i + 1, Len(ready))
       /\\ IF ready[i].kind = "backstory"
          THEN ApplyBackstory(ready[i]) /\\ UNCHANGED <<episodes, writtenUntil>>
          ELSE ApplyEpisodes(ready[i]) /\\ UNCHANGED <<mem, recentFrom, awaitedUntil, latestBackstory>>
"""

MUTANTS = [
    (
        "AddEpisodesToMemory.add が、書いた所の印を見ずに入れる",
        "    IF writtenUntil # None /\\ j.until <= writtenUntil\n",
        "    IF FALSE\n",
        "no_duplicates.cfg",
        "NoEpisodeWrittenTwice",
    ),
    (
        "AsyncEventExecutor が、Being ごとの届いた順でなく、どの結果からでも反映する",
        APPLY_IN_ORDER,
        APPLY_ANY,
        "no_loss_when_leave_waits.cfg",
        "NoSilentLoss",
    ),
    (
        "ShortTermMemory.end_turn が、上限で外したときに待っているいきさつをやめない",
        "        aw1 == IF forced /\\ awaitedUntil # None /\\ awaitedUntil <= fu THEN None ELSE awaitedUntil\n",
        "        aw1 == awaitedUntil\n",
        "no_loss_when_leave_waits_long.cfg",
        "NoSilentLoss",
    ),
    (
        "AsyncEventExecutor.shutdown が、捨てた書き起こしを shutdown_timeout として知らせない",
        '    /\\ counted\' = counted \\cup UNION {pending[i].material : i \\in {k \\in 1..Len(pending) : pending[k].kind = "episodes"}}\n',
        "    /\\ counted' = counted\n",
        "no_loss_when_leave_waits.cfg",
        "NoSilentLoss",
    ),
    (
        "MemoryTurn.separate_on_leaving が、書いた所が今のターンより先でもターンを進めない",
        "    /\\ turn' = IF writtenUntil > turn THEN turn + 1 ELSE turn\n",
        "    /\\ turn' = turn\n",
        "no_loss_when_leave_waits.cfg",
        "NoSilentLoss",
    ),
]


def run_tlc(directory: Path, config: str) -> str:
    return subprocess.run(
        ["tlc", "-workers", "8", "-metadir", str(directory / "meta"), "-config", config, "MemoryWriting.tla"],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=600,
    ).stdout


def main() -> int:
    source = (HERE / "MemoryWriting.tla").read_text(encoding="utf-8")
    failed = 0
    for name, old, new, config, expected in MUTANTS:
        if source.count(old) != 1:
            print(f"STALE  {name}: the model no longer has exactly one copy of the text this mutant changes")
            failed += 1
            continue
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "MemoryWriting.tla").write_text(source.replace(old, new), encoding="utf-8")
            shutil.copy(HERE / config, directory / config)
            out = run_tlc(directory, config)
        if f"Invariant {expected} is violated" in out:
            print(f"CAUGHT {name}: {expected} is violated ({config})")
        else:
            verdict = next(
                (line for line in out.splitlines() if "violated" in line or "No error" in line or "Error" in line),
                out[-300:],
            )
            print(f"MISSED {name}: expected {expected} to be violated ({config}), got: {verdict}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
