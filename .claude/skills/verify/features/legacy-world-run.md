# 古い世界の run と fuzz

古い世界 (profile に `"world"` が無い) の run です。`trace.jsonl` に細かいイベントが入り、HTML ビューアと Being の snapshot が出ます。`make fuzz-scenario` に JSON のシナリオを渡すと、古い世界で、でたらめに行動するスタブを多数のシードで回し、例外や内部の番号の漏れを探します。新しい世界の fuzz は [新しい世界の run](./game-world-run.md) にあります。

## Sub-features

- `legacy-run`: `smoke_stub` を回し、`[done]` で終わる
- `legacy-viewers`: `trace.html`、`viewer.html`、`timeline.html`、`prompt.html` が出る
- `legacy-trace`: `trace.jsonl` に tick ごとのイベントが入る
- `legacy-snapshot`: `OUT/snapshots/` に Being ごとの snapshot が出る (profile が `snapshot_save` を有効にしているとき)
- `fuzz`: でたらめに行動するスタブで、例外・漏れ・記録されない行動を探す

## How to get to it (user POV)

- `make experiment EXPERIMENT_PROFILE=smoke_stub OUT=...`
- `make build-trace-viewer RUN_DIR=...`
- `make fuzz-scenario SCENARIO=data/scenarios/<古い世界の JSON> SEEDS=0-19`

## Driving it with verify

Preconditions:

- `$V doctor smoke_stub` が `doctor: OK`
- `var/verify/legacy-run` が無い

- **回す。** `$V run legacy-run smoke_stub` を打つ。`[html] trace.html: ...` などが 4 行出て、最後に `[done] outcome=TIMEOUT last_tick=2` と `exit=0` が出る。
- **trace を見る。** `$V inspect legacy-run summary` を打つ。`trace kinds` に `run_start` と `run_end` 以外の種類が並ぶ。
- **ビューアを見る。** `ls var/verify/legacy-run/*.html` で 4 つの HTML があることを確かめる。中身を目で見るなら、ユーザーにパスを渡して開いてもらう。
- **fuzz を回す。** `uv run python scripts/fuzz_scenario_with_random_agents.py --scenario data/scenarios/mine_village_v1.json --seeds 0-1 --ticks 5 2>&1 | tee var/verify/fuzz-<題>.log` を打つ。失敗したシードは、理由 (`exception`、`leak` など) つきで出る。

## Gotchas

- `smoke_stub` の結末は、上限の tick で止まると `TIMEOUT` になる。新しい世界の `ROUND_LIMIT_REACHED` とは名前が違う
- fuzz はシナリオの形式で世界を選ぶ (D2431)。JSON なら古い世界、YAML と `SCENARIO` を省いたときは新しい世界で回る。古い世界で回すときは JSON を明示する
- fuzz の既定は 20 シード × 40 tick で時間がかかる。手元で試すときはシードと tick を絞る
- 古い世界のコードは削除が進んでいる (`docs/game/world_architecture.md`)。新しい機能の確かめは新しい世界で行う
