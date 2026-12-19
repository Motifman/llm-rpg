# 古い世界の run

古い世界 (`world_graph`) の run を回すときと、古い世界のコードを変えるときの決まり。古い世界のコードと一緒に消す (#2236)。新しい世界の手順は CLAUDE.md の「実験の進め方」にある。

古い世界は、`"world"` を書かない profile で回る。シナリオは JSON。`make` を通さず、`scripts/run_scenario_experiment.py` を `--profile` も `--experiment-config` も無しで直接呼んだときも、古い世界のスタブで回る。

## コマンド

```bash
# 実 LLM を呼ばず、配線を確かめる。
make experiment EXPERIMENT_PROFILE=smoke_stub OUT=/tmp/llm-rpg-smoke

# scenario だけ一時的に変える。
make experiment EXPERIMENT_PROFILE=memory_jev_mine_v1_v41_thinking_capped_being_memory \
    SCENARIO=data/scenarios/survival_island_v3_coop.json \
    OUT=var/runs/<run_id>

# snapshot を保存して、別 run で再開する。
make experiment-with-snapshot EXPERIMENT_PROFILE=memory_jev_mine_v1_v41_thinking_capped_being_memory OUT=var/runs/<run_id>
make experiment-resume EXPERIMENT_PROFILE=memory_jev_mine_v1_v41_thinking_capped_being_memory \
    OUT=var/runs/<run_id>_resume \
    SNAPSHOT_LOAD_DIR=var/runs/<run_id>/snapshots
```

`experiment-with-snapshot`、`experiment-resume`、`experiment-publish`、`experiment-survival`、`experiment-survival-coop` は古い世界だけのもの。`EXPERIMENT_PROFILE` を省くと、run を始めずに止まる。古い世界の本命は `memory_jev_mine_v1_v41_thinking_capped_being_memory` で、実 LLM を呼ぶ。費用がかかるので、1 本ごとにユーザーの承認を取ってから回す。

`make fuzz-scenario` は、JSON のシナリオを渡したときだけ古い世界で回る (D2431)。

## run 後に残るもの

`trace.jsonl` に細かいイベントが残り、`trace.html`・`viewer.html`・`timeline.html`・`prompt.html` も出る。`trace.jsonl` の形は [trace_format.md](trace_format.md) にある。run 前に決めた「見たい trace」が `trace.jsonl` に出ているかを確かめる。

## `survival_island_v3_coop`（協力シナリオ）を回すとき: `--max-world-ticks 240` を使う

`data/scenarios/survival_island_v3_coop.json` は「協調に失敗すると漂流確定 (stranded) になる」シナリオで、
`stranded_at_tick: 240`（`estimated_ticks` も 240）で設計されている。**`--max-world-ticks` にこれより小さい値を渡すと
stranded 判定が発火する前に実験が打ち切られ、協調が破綻したかどうかを一度も観測できない**（M7 実走で
`--max-world-ticks 200` を指定してしまい、この失敗が起きた）。

```bash
make experiment-survival-coop EXPERIMENT_PROFILE=memory_jev_mine_v1_v41_thinking_capped_being_memory \
                OUT=var/runs/m7_coop_r1
# 等価 (make experiment 直接):
make experiment EXPERIMENT_PROFILE=memory_jev_mine_v1_v41_thinking_capped_being_memory \
                SCENARIO=data/scenarios/survival_island_v3_coop.json \
                MAX_WORLD_TICKS=240 OUT=var/runs/m7_coop_r1
```

`make experiment-survival-coop` は `MAX_WORLD_TICKS=240` / `PUBLISH=1` を既定に固定したショートカット
（`make experiment-survival` の v2 版に相当）。他シナリオ (`survival_island_v2` など) の既定値には影響しない。

## Snapshot と途中再開 (Issue #470)

- snapshot は 1 ファイル 1 Being (`being_w{world_id}_p{player_id}.json`)
- `_metadata.source_scenario` が埋め込まれ、別シナリオへ読み込むと警告と trace イベント (`snapshot_load`) で見える
- 保存・読み込みは `TraceEventKind.SNAPSHOT_SAVE` / `SNAPSHOT_LOAD` に必ず 1 件残る
- 保存失敗は警告のみで実験は成功扱い (実験データを守る)。読み込み失敗は開始前に即終了 (壊れた状態で始めない)
- 記憶の部品を消して snapshot のキーが無くなったら、`src/ai_rpg_world/application/being/removed_memory_payload_keys.py` の表に足す。古い snapshot に残るそのキーは読み込みで捨て、件数が `snapshot_load` の `removed_memory_keys` に残る (`docs/design_decisions.md` の D1631-5)
- 世界の保存項目とBeingの記憶本文は別の入口で扱う。廃止した旧追跡の世界キーは世界snapshot側で除き、`snapshot_load.removed_world_subsystems`に件数を残す。Beingは記憶の種類の所有宣言を持たないので、古いsnapshotに残る宣言はどの文字列も読み捨て、種類別の件数を`removed_declared_memory_kinds`に記録する (D1469-1)。`persona`の無い古いsnapshotの仮の名前と一人称は読み捨て、`removed_legacy_identities`に残す (D1469-2)。未知キーや現役キー欠落を一律に無視しない（D1893 / D1893-5）。
- 誰がどのプレイヤーを動かしているか (`PlayerBeings`) は世界の snapshot の `player_beings` に入る。欄の無い古い snapshot は Being の snapshot の番号から作り直し、読んだ先を `snapshot_load.player_beings_source` に残す (D1928)
- 詳細は `docs/design_decisions.md` の #15-#18

## プロンプトの本文にツールの名前を書くとき

そのツールがこの世界で使えるかを `ToolExposure.is_exposed` (`src/ai_rpg_world/application/llm/tool_exposure.py`) で確かめ、使えるときだけ書く。ツールの一覧から消したのに本文が勧め続けると、エージェントは無いツールを呼ぶ。`tests/demos/test_disabled_tools_vanish_from_the_prompt.py` が、ツールを 1 つずつ無効にして、プロンプトに名前が残らないことを総当たりで見張る。

## Gist 自動 publish (リモート実験を依頼者と共有)

実行終了時に成果物 (trace.jsonl + report.md + trace.html + scenario.json + **viewer.html**) を **secret gist に一括アップロード**し、`htmlpreview.github.io` 経由のプレビュー URL も同時表示します。

```bash
# make 経由 (推奨)
make experiment-publish EXPERIMENT_PROFILE=<古い世界の profile> SCENARIO=data/scenarios/forbidden_library_demo.json

# 等価
make experiment EXPERIMENT_PROFILE=<古い世界の profile> SCENARIO=... PUBLISH=1

# スクリプト直接
python scripts/run_scenario_experiment.py \
    --scenario data/scenarios/forbidden_library_demo.json \
    --publish-gist
```

実行終了時に出力されるログ:

```
[gist] https://gist.github.com/<user>/<id>
[viewer] https://htmlpreview.github.io/?https://gist.githubusercontent.com/<user>/<id>/raw/06_viewer.html
[legacy-html] https://htmlpreview.github.io/?https://gist.githubusercontent.com/<user>/<id>/raw/03_trace.html
```

`[viewer]` URL を開くと **playback 再生 + 空間マップ + memo パネル付き** の Cytoscape インタラクティブ viewer (PR #213 系) が表示されます。`[legacy-html]` は旧 Mermaid シーケンス図 viewer (jq/grep 派向け)。

オプション:

| flag | 説明 |
|------|------|
| `--publish-gist-public` | secret ではなく public gist にする (既定 secret) |
| `--publish-gist-desc "..."` | gist の説明文を上書き |

### viewer.html の自動生成

`publish_experiment_gist.py` は publish 直前に `viewer.html` を build します (既に存在すれば skip)。`trace.jsonl` と `scenario.json` (任意) から自動的に Cytoscape inline viewer を生成。

Cytoscape の取得 (初回のみネット越し、以降キャッシュ) が失敗した場合は警告のみで publish は続行します (旧 trace.html はあるので可視化手段はゼロにならない)。

`--no-build-viewer` で viewer 自動生成を抑止できます。

### 後追い publish (実験はすでに済んでいるが、後から gist 化したい)

```bash
python scripts/publish_experiment_gist.py var/runs/forbidden_library_demo-20260524-xxx
# viewer.html が無ければ自動で build される
```

### 前提

- `gh` CLI がインストール済み (`gh --version`)
- `gh auth status` で認証済み
- gist 作成権限 (`gist` scope)
- viewer 自動生成のため初回のみ Cytoscape の download (~400KB)。以降は `~/.cache/llm-rpg-viewer/` から読む

## サーバの画面で回す

FastAPI サーバとブラウザで tick loop を回す手順は [demos/two_agent_world_issue.md](demos/two_agent_world_issue.md)。

## 退役した実験

2 体の協調を観察する relay_puzzle の実験 (`make experiment-relay*`、`scripts/run_relay_puzzle_experiment.py`、`data/scenarios/relay_puzzle_demo.json`) は、#1631 で退役させた。当時の記録は [experiments/relay_puzzle_run_history.md](experiments/relay_puzzle_run_history.md) に残す。
