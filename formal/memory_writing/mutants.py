import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

MUTANTS = [
    (
        "AddEpisodesToMemory.add が、書いた範囲を見ずに入れる",
        "    IF Span(j.from, j.until) \\cap writtenSpans # {}\n",
        "    IF FALSE\n",
        "no_duplicates.cfg",
        "NoEpisodeWrittenTwice",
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
    (
        "AddEpisodesToMemory.add が、書いた範囲と重なるかでなく、書いた所の印までかで捨てる (D2417 の前の判定)",
        "    IF Span(j.from, j.until) \\cap writtenSpans # {}\n",
        "    IF writtenUntil # None /\\ j.until <= writtenUntil\n",
        "no_loss.cfg",
        "NoSilentLoss",
    ),
    (
        "ShortTermMemory.mark_written_in_episodes が、離れるときに外れた範囲まで書いたことにする",
        "          /\\ writtenSpans' = IF rest = {} THEN writtenSpans ELSE writtenSpans \\cup Span(Max(recentFrom, writtenUntil + 1), MaxOf({x[1] : x \\in mem}))\n",
        "          /\\ writtenSpans' = IF rest = {} THEN writtenSpans ELSE writtenSpans \\cup Span(0, MaxOf({x[1] : x \\in mem}))\n",
        "no_loss.cfg",
        "NoSilentLoss",
    ),
    (
        "GameWorldPlay.play が、終わりの shutdown で不具合が見つかる前に、終わりの印を書く (D2563 の前の順)",
        '    /\\ phase = "shutting"\n    /\\ ready = <<>>\n    /\\ ~defect\n',
        '    /\\ phase = "shutting"\n    /\\ ready = <<>>\n',
        "stops_on_defect.cfg",
        "DefectStopsTheRun",
    ),
    (
        "MemoryWritingOnThreads.shutdown が、不具合を投げずに中断の印まで進ませる",
        '    /\\ phase = "stopping"\n    /\\ ready = <<>>\n    /\\ ~defect\n',
        '    /\\ phase = "stopping"\n    /\\ ready = <<>>\n',
        "stops_on_defect.cfg",
        "DefectStopsTheRun",
    ),
    (
        "MemoryWritingOnThreads が、記憶に入れる所の不具合をどこにも残さない",
        "    /\\ counted' = LostWith(Head(ready))\n",
        "    /\\ counted' = counted\n",
        "no_loss.cfg",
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
