# シナリオを回すときの補足

実験の入口、profile の選び方、標準コマンドは CLAUDE.md の「実験の進め方」にある。ここには、そこに書ききれないことだけを置く。古い世界 (JSON のシナリオ) の分は [old_world_runs.md](old_world_runs.md) にある。

## 新しいシナリオを試す

1. `data/scenarios/<シナリオ>.yaml` を作る。既存の `mine_village_v2.yaml`、`station_drill_v2.yaml` を参考にする
2. `make fuzz-scenario SCENARIO=data/scenarios/<シナリオ>.yaml` で、例外と内部番号の漏れが無いことを見る (実 LLM なし)
3. `make experiment SCENARIO=data/scenarios/<シナリオ>.yaml MAX_WORLD_TICKS=3` で、スタブの run を回し、プロンプトの出方を見る (実 LLM なし)
4. 実 LLM で回すときは、`"world": "game_world"` と `"scenario"` を書いた profile を `data/experiment_profiles/` に作り、名前を付けて回す

`make experiment` の既定は新しい世界なので、JSON のシナリオだけを渡すと、run は始まらずに止まる。JSON のシナリオを回すときは、古い世界の profile も渡す。

## 記録を読む

`OUT` を省くと `var/runs/<シナリオ名>-<時刻>/` に残る。

- どんな run だったか: `uv run python scripts/build_run_analysis.py <OUT>` で `<OUT>/analysis.html` を作る。LLM は呼ばない。`--compare-with <別の OUT>` で、数を並べて見られる
- 要約、転機、面白かった所、直したい所の文も要るとき: `/trace-analysis <OUT>`。AI が run を通読して書き、同じ画面に入れる
- プロンプトと選ばれた行動: `uv run python scripts/build_prompt_viewer.py <OUT>` で HTML にする。元は `prompt_dataset/calls.jsonl`
- 選んだ行動がどうなったか: `prompt_dataset/turn_results.jsonl`。欄の意味は [D2672](design_decisions/D2672.md)
- 何が起きて、誰にどの文が届いたか: `prompt_dataset/observations.jsonl`。欄の意味は [D2672-4](design_decisions/D2672-4.md)
- 記録に抜けや食い違いが無いか: `uv run python scripts/check_prompt_dataset.py --run-dir <OUT>`
- 複数の run を横断して引く: `uv run python scripts/build_run_index.py` で `docs/experiments/run_index.jsonl` に足し、`jq` で引く
- 終わりの世界と記憶: `world.sqlite` と `beings.sqlite`。表の形は [persistence.md](environment_model/design/persistence.md)

## はまりどころ

- モデル (`LLM_MODEL`) は環境変数で渡しても効かない。profile の `runtime_config` に書く
- 接続先 (`OPENAI_API_BASE`) も profile に書く。書かないと、環境変数や `.env` に残った値を litellm が拾い、思っていない接続先に送ることがある
- `var/` は git 管理外なので、残したい結果は Issue か PR に貼る
- 同じ条件でも、LLM の返事が変わるので結末は変わる。比べるときは、同じ commit と同じモデルで複数回回す
- 実行中に `CompletionTokensDetails` の Pydantic の警告が出ることがある。run は続く
