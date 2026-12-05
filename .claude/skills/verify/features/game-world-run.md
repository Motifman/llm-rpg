# 新しい世界の run

新しい世界 (`"world": "game_world"`) の profile で `make experiment` を回すと、廃坑の山村 (`mine_village_v2.yaml`) で 4 人が巡りごとに 1 手ずつ選び、決めた巡りの数で止まります。`OUT` には、実際に使われた設定、報告、エージェントへの全呼び出し、世界と記憶の終わりの状態が残ります。

## Sub-features

- `gw-run-start`: profile を読んで世界を開き、決めた巡りまで回して `[done]` で終わる
- `gw-run-config`: `experiment.config.resolved.json` に profile・シナリオの hash・tick 数・git commit が残る
- `gw-run-report`: `report.md` に結末、巡りの数、終わったターンの数、記録した呼び出しの数、失敗の数が出る
- `gw-run-end-state`: `world.sqlite` に世界の集約が、`beings.sqlite` に Being の状態が残る
- `gw-run-tick-limit`: `MAX_WORLD_TICKS` で巡りの数を変えられる

## How to get to it (user POV)

- `make experiment EXPERIMENT_PROFILE=smoke_stub_game_world OUT=...`
- `make experiment EXPERIMENT_PROFILE= EXPERIMENT_CONFIG=path.json OUT=...` (`"world": "game_world"` を書いた設定 JSON)

## Driving it with verify

Preconditions:

- `$V doctor smoke_stub_game_world` が `doctor: OK`
- `var/verify/gw-run` が無い

- **回す。** `$V run gw-run smoke_stub_game_world` を打つ。出力の最後に `[done] outcome=ROUND_LIMIT_REACHED last_tick=3` と `exit=0` が出る。
- **設定を確かめる。** `$V inspect gw-run summary` を打つ。1〜3 行目に `profile=smoke_stub_game_world world=game_world scenario=data/scenarios/mine_village_v2.yaml`、`max_world_ticks=3 llm_client=stub`、今の commit が出る。
- **報告を確かめる。** 同じ出力の `report.md (head)` に、`outcome: ROUND_LIMIT_REACHED`、`finished turns: 12`、`LLM calls written to prompt_dataset: 12 (not written: 0)`、`memory writing failures: none` が出る。
- **行動を確かめる。** 同じ出力の最後に、tick 0〜2 の 4 人ぶん、合わせて 12 行の `choose_action -> speak {"content": "ふむ", ...}` が並ぶ。
- **終わりの状態を確かめる。** `$V inspect gw-run world world_clock` を打つ。`{"now": 3, ...}` が出る。`$V inspect gw-run world whereabouts` で、4 人の居場所が出る。
- **巡りの数を変える。** `$V run gw-run-1 smoke_stub_game_world MAX_WORLD_TICKS=1` を打つ。`last_tick=1` で終わり、`summary` の呼び出しは 4 件になる。

## Gotchas

- 新しい世界の `trace.jsonl` には `run_start` と `run_end` しか入らない。「trace にイベントが無い」ことは、何も起きなかった証拠にならない。calls と `world.sqlite` を見る
- 新しい世界は snapshot を書かない。`[warn] the game world does not save snapshots yet` が出るのは正常。続きから回すには [再開](./game-world-resume.md) を使う
- HTML ビューア (`trace.html` など) は新しい世界では出ない
- 作業ツリーが dirty だと、`summary` に `dirty=True` が出る。未コミットの変更込みで回ったということなので、どの変更を確かめたのかを報告に書く
- `outcome` は、巡りの上限で止まれば `ROUND_LIMIT_REACHED`。全員が死ぬなど、別の結末で止まったときは別の値になる
