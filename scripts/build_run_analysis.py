"""新しい世界の run 1 本の記録から、数字と表を入れた 1 枚の HTML を作る。LLM は呼ばない。

    uv run python scripts/build_run_analysis.py var/runs/<run_id>
    uv run python scripts/build_run_analysis.py var/runs/<run_id> --compare-with var/runs/<別の run_id>

分析の文を AI が書くとき (`trace-analysis` スキル) は、次の順に使う。

    uv run python scripts/build_run_analysis.py var/runs/<run_id> --material <通読する材料の書き先>
    uv run python scripts/build_run_analysis.py var/runs/<run_id> --written <書いた文の JSON>

HTML にはプロンプトの全文が入る。手元で読むためのもので、公開は頼まれたときだけ行う。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from ai_rpg_world.experiment.infrastructure.recorded_run import NotAGameWorldRun
from ai_rpg_world.experiment.infrastructure.run_analysis import analyze_run
from ai_rpg_world.experiment.infrastructure.run_analysis_material import material_of
from ai_rpg_world.experiment.infrastructure.run_analysis_page import page_of
from ai_rpg_world.experiment.infrastructure.written_analysis import WrittenAnalysisRefused, read_written_analysis


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--compare-with", type=Path, default=None, help="数を並べて見る、別の run の OUT")
    parser.add_argument("--out", type=Path, default=None, help="省くと <run_dir>/analysis.html")
    parser.add_argument("--material", type=Path, default=None, help="画面は作らず、run を通読するための文を書く")
    parser.add_argument("--written", type=Path, default=None, help="AI が書いた分析の文。引用が記録に無ければ断る")
    args = parser.parse_args(argv)
    try:
        analysis = analyze_run(args.run_dir)
        if args.material is not None:
            args.material.write_text(material_of(analysis), encoding="utf-8")
            print(args.material)
            return 0
        compared = None if args.compare_with is None else analyze_run(args.compare_with)
        written = None if args.written is None else read_written_analysis(args.written, analysis)
    except (NotAGameWorldRun, WrittenAnalysisRefused) as error:
        print(error, file=sys.stderr)
        return 2
    out: Path = args.out or args.run_dir / "analysis.html"
    out.write_text(page_of(analysis, compared, written), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
