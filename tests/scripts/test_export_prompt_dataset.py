"""scripts/export_prompt_dataset.py の Hugging Face export 挙動を保証する。"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

pytest.importorskip("datasets")
pytest.importorskip("pyarrow")

from datasets import load_dataset
from scripts.export_prompt_dataset import export_prompt_dataset

from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    compute_request_hash,
    reconstruct_request,
)
from tests.support.recorded_run_files import CHOOSING, WRITING, record_run, result, told


class TestExportPromptDataset:
    """export_prompt_dataset が、新しい世界の run の prompt_dataset を Parquet の dataset に変えることを保証する。"""

    def test_single_run_export_load_dataset_and_reconstruct_request(self, tmp_path: Path) -> None:
        """単一 run を export すると、既定 config と sidecar から request を復元できる。"""

        run_dir = record_run(
            tmp_path / "run-a", {"call-a1": CHOOSING}, {"call-a1": result()}, system="あなたはエイダです。"
        )
        out_dir = tmp_path / "dataset_single"

        summary = export_prompt_dataset(run_dirs=[run_dir], out_dir=out_dir)

        assert summary.turns_count == 1
        assert summary.system_prompts_count == 1
        assert summary.toolsets_count == 1
        assert summary.runs_count == 1
        assert (out_dir / "README.md").is_file()
        assert (out_dir / "dataset_infos.json").is_file()
        assert (out_dir / "raw" / "run-a" / "capture_status.json.gz").is_file()
        assert (out_dir / "raw" / "run-a" / "calls.jsonl.gz").is_file()

        turns = load_dataset(str(out_dir), download_mode="force_redownload")["train"]
        system_prompts = load_dataset(str(out_dir), "system_prompts", download_mode="force_redownload")["train"]
        toolsets = load_dataset(str(out_dir), "toolsets", download_mode="force_redownload")["train"]
        runs = load_dataset(str(out_dir), "runs", download_mode="force_redownload")["train"]

        assert len(turns) == 1
        assert len(system_prompts) == 1
        assert len(toolsets) == 1
        assert len(runs) == 1
        assert json.loads(turns[0]["result"])["outcome"] == "DONE"

        system_by_id = {row["system_prompt_id"]: row for row in system_prompts}
        toolsets_by_id = {row["toolset_id"]: row for row in toolsets}
        restored = reconstruct_request(turns[0], system_by_id, toolsets_by_id)

        assert restored["messages"][0]["content"] == "あなたはエイダです。"
        assert restored["tools"][0]["function"]["name"] == "speak"
        request = json.loads(turns[0]["request"])
        assert request["request_hash"] == compute_request_hash(request["kwargs"])

    def test_multiple_runs_deduplicate_system_prompts_and_toolsets(self, tmp_path: Path) -> None:
        """複数 run export では system prompt と toolset を hash id で重複排除する。"""

        run_a = record_run(
            tmp_path / "run-a", {"call-a1": CHOOSING}, {"call-a1": result()}, system="共通 system prompt"
        )
        run_b = record_run(
            tmp_path / "run-b", {"call-b1": CHOOSING}, {"call-b1": result()}, system="共通 system prompt"
        )
        out_dir = tmp_path / "dataset_multi"

        summary = export_prompt_dataset(run_dirs=[run_a, run_b], out_dir=out_dir)

        turns = load_dataset(str(out_dir), download_mode="force_redownload")["train"]
        system_prompts = load_dataset(str(out_dir), "system_prompts", download_mode="force_redownload")["train"]
        toolsets = load_dataset(str(out_dir), "toolsets", download_mode="force_redownload")["train"]

        assert summary.turns_count == 2
        assert len(system_prompts) == 1
        assert len(toolsets) == 1
        assert sorted(row["run_id"] for row in turns) == ["run-a", "run-b"]

    def test_split_map_assigns_runs_without_random_turn_split(self, tmp_path: Path) -> None:
        """split-map を渡すと run 単位で train / validation に割り当てる。"""

        run_a = record_run(tmp_path / "run-a", {"call-a1": CHOOSING}, {"call-a1": result()}, system="sys-a")
        run_b = record_run(tmp_path / "run-b", {"call-b1": CHOOSING}, {"call-b1": result()}, system="sys-b")
        split_map = tmp_path / "split.json"
        split_map.write_text(
            json.dumps({"train": ["run-a"], "validation": ["run-b"]}),
            encoding="utf-8",
        )
        out_dir = tmp_path / "dataset_split"

        export_prompt_dataset(
            run_dirs=[run_a, run_b],
            out_dir=out_dir,
            split_map_path=split_map,
        )

        turns = load_dataset(str(out_dir), download_mode="force_redownload")

        assert sorted(turns.keys()) == ["train", "validation"]
        assert turns["train"][0]["run_id"] == "run-a"
        assert turns["validation"][0]["run_id"] == "run-b"

    def test_memory_writing_calls_are_exported_without_a_result(self, tmp_path: Path) -> None:
        """書き起こしの呼び出しも 1 行になり、result と turn_result は空で、行動を選んだ行の result はそのまま入る。"""
        run_dir = record_run(tmp_path / "run-a", {"w": WRITING, "a": CHOOSING}, {"a": result("REFUSED", "BUSY")})
        out_dir = tmp_path / "dataset"

        export_prompt_dataset(run_dirs=[run_dir], out_dir=out_dir)

        writing, choosing = load_dataset(str(out_dir), download_mode="force_redownload")["train"]
        assert (writing["phase"], writing["result"], writing["turn_result"]) == (WRITING, None, None)
        assert json.loads(choosing["result"])["reason_code"] == "BUSY"

    @pytest.mark.parametrize(
        ("results", "error"),
        [({"b": result()}, "missing llm_call_id='a'"), ({}, "turn_results.jsonl is missing")],
    )
    def test_choice_without_a_result_stops_the_export(
        self, results: dict[str, dict[str, object]], error: str, tmp_path: Path
    ) -> None:
        """行動を選んだ呼び出しに結果が無い run と、結果のファイルが無い run は止まり、前の出力を消さない。"""
        run_dir = record_run(tmp_path / "run-a", {"a": CHOOSING}, results)
        out_dir = tmp_path / "dataset"
        out_dir.mkdir()
        (out_dir / "kept").touch()

        with pytest.raises(ValueError, match=error):
            export_prompt_dataset(run_dirs=[run_dir], out_dir=out_dir)

        assert (out_dir / "kept").exists()

    def test_observations_are_archived_when_the_run_has_them(self, tmp_path: Path) -> None:
        """観測の記録がある run では、生の記録の書庫にそのまま入る。この記録が入る前の run も止まらずに書き出せる。"""
        rows = [told(0, {"a": "鐘が鳴った。"})]
        new = record_run(tmp_path / "new", {"a": CHOOSING}, {"a": result()}, observations=rows)
        old = record_run(tmp_path / "old", {"a": CHOOSING}, {"a": result()})
        out_dir = tmp_path / "dataset"

        export_prompt_dataset(run_dirs=[new, old], out_dir=out_dir)

        [archived] = out_dir.rglob("observations.jsonl.gz")
        assert "new" in archived.parts
        assert gzip.decompress(archived.read_bytes()) == (new / "prompt_dataset" / "observations.jsonl").read_bytes()

    def test_unreadable_line_stops_the_export(self, tmp_path: Path) -> None:
        """読めない行のある run は、その行を黙って落とさずに止まる。"""
        run_dir = record_run(tmp_path / "run-a", {"a": CHOOSING}, {"a": result()})
        with (run_dir / "prompt_dataset" / "calls.jsonl").open("a") as lines:
            lines.write("{")

        with pytest.raises(ValueError, match="calls.jsonl:2"):
            export_prompt_dataset(run_dirs=[run_dir], out_dir=tmp_path / "dataset")

    @pytest.mark.parametrize("name", ["calls", "system_prompts", "toolsets"])
    def test_run_without_one_of_the_files_is_not_exported(self, name: str, tmp_path: Path) -> None:
        """呼び出し、system prompt、ツールの記録がファイルごと無い run は、空の表を書き出さず、ファイルの名前を挙げて止まる。"""
        run_dir = record_run(tmp_path / "run-a", {"a": CHOOSING}, {"a": result()})
        (run_dir / "prompt_dataset" / f"{name}.jsonl").unlink()

        with pytest.raises(ValueError, match=f"{name}.jsonl is missing"):
            export_prompt_dataset(run_dirs=[run_dir], out_dir=tmp_path / "out")
