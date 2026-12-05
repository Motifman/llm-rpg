import argparse
import collections
import json
import sqlite3
import sys
from pathlib import Path


def _resolved(out: Path) -> dict:
    return json.loads((out / "experiment.config.resolved.json").read_text(encoding="utf-8"))


def _calls(out: Path) -> list[dict]:
    path = out / "prompt_dataset" / "calls.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _user_text(call: dict) -> str:
    return "\n".join(m.get("content", "") for m in call["prompt"]["messages"] if m["role"] == "user")


def summary(out: Path) -> None:
    r = _resolved(out)
    rc = r.get("runtime_config_source") or {}
    print(f"profile={r.get('profile')} world={r.get('world')} scenario={r.get('scenario_path')}")
    print(
        f"max_world_ticks={r.get('max_world_ticks')} llm_client={rc.get('LLM_CLIENT', 'stub')} model={rc.get('LLM_MODEL')}"
    )
    git = r.get("git") or {}
    print(f"git commit={git.get('commit')} branch={git.get('branch')} dirty={git.get('dirty')}")
    report = out / "report.md"
    if report.exists():
        print("--- report.md (head)")
        print("\n".join(report.read_text(encoding="utf-8").splitlines()[:14]))
    kinds = collections.Counter(
        json.loads(l).get("kind") for l in (out / "trace.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()
    )
    print(f"--- trace kinds: {dict(kinds)}")
    calls = _calls(out)
    print(f"--- prompt_dataset calls: {len(calls)}")
    for c in calls:
        o = c.get("output") or {}
        print(
            f"tick={c.get('world_tick')} turn={c.get('turn_index')} {c.get('character_name')} {c.get('phase')} -> {o.get('tool')} {json.dumps(o.get('arguments'), ensure_ascii=False)}"
        )


def prompt(out: Path, who: str | None, index: int) -> None:
    calls = [c for c in _calls(out) if who is None or who in (c.get("being_id"), c.get("character_name"))]
    if not calls:
        sys.exit(f"no prompt_dataset call for {who!r} in {out}")
    c = calls[index]
    print(f"# tick={c.get('world_tick')} turn={c.get('turn_index')} {c.get('character_name')} phase={c.get('phase')}")
    print(_user_text(c))


def grep_prompt(out: Path, needle: str) -> None:
    hits = [c for c in _calls(out) if needle in _user_text(c)]
    print(f"{len(hits)} of {len(_calls(out))} user prompts contain {needle!r}")
    for c in hits[:5]:
        print(f"  tick={c.get('world_tick')} turn={c.get('turn_index')} {c.get('character_name')}")
    sys.exit(0 if hits else 1)


def world(out: Path, kinds: list[str]) -> None:
    db = sqlite3.connect(f"file:{out / 'world.sqlite'}?mode=ro", uri=True)
    rows = db.execute("SELECT kind, key, state FROM world_state ORDER BY kind, key").fetchall()
    if not kinds:
        print(sorted({k for k, _, _ in rows}))
        return
    for kind, key, state in rows:
        if kind in kinds:
            print(f"[{kind} / {key}] {state}")


def main() -> None:
    p = argparse.ArgumentParser(description="Read the evidence a verification run left in its OUT directory.")
    p.add_argument("out", type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    pp = sub.add_parser("prompt")
    pp.add_argument("--who")
    pp.add_argument("--index", type=int, default=-1)
    pg = sub.add_parser("grep-prompt")
    pg.add_argument("needle")
    pw = sub.add_parser("world")
    pw.add_argument("kinds", nargs="*")
    a = p.parse_args()
    if a.cmd == "summary":
        summary(a.out)
    elif a.cmd == "prompt":
        prompt(a.out, a.who, a.index)
    elif a.cmd == "grep-prompt":
        grep_prompt(a.out, a.needle)
    else:
        world(a.out, a.kinds)


if __name__ == "__main__":
    main()
