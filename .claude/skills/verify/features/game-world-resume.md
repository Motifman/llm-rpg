# 新しい世界の再開

新しい世界で止めた run を、別の `OUT` で続きから回します。前の run の `world.sqlite` と `beings.sqlite` を写して開くので、時計・居場所・記憶はそこから続き、前の run の証拠は書き換わりません。

## Sub-features

- `resume-continue`: 前の run の最後の巡りから数え、`MAX_WORLD_TICKS` の巡りだけ回す
- `resume-source-untouched`: 前の run の `world.sqlite` は変わらない
- `resume-random`: 乱数は前の run の続きから引く。`SCENARIO_RANDOM_SEED` は使わない

## How to get to it (user POV)

- `make experiment-resume-game-world EXPERIMENT_PROFILE=<profile> OUT=<新しい OUT> RESUME_FROM=<前の OUT> MAX_WORLD_TICKS=<回す巡りの数>`

## Driving it with verify

Preconditions:

- [新しい世界の run](./game-world-run.md) の手順で `gw-run` を回してある (3 巡りで止まり、`world_clock` は `now: 3`)
- `var/verify/gw-resume` が無い

- **続きから回す。** `$V resume gw-resume gw-run smoke_stub_game_world MAX_WORLD_TICKS=2` を打つ。出力に `[resume] from .../var/verify/gw-run; random draws continue from it` が出て、最後が `[done] outcome=ROUND_LIMIT_REACHED last_tick=5` と `exit=0` になる。
- **続いたことを確かめる。** `$V inspect gw-resume world world_clock` を打つ。`{"now": 5, ...}` が出る。`$V inspect gw-resume summary` の呼び出しは `tick=3` と `tick=4` の 8 件になる。
- **記憶が続いたことを確かめる。** `$V inspect gw-resume prompt --who ミオ --index 0` を打つ。【直近の出来事】に、前の run の巡りの `ハルが「ふむ」と言った。` が残っている。
- **元が変わっていないことを確かめる。** `$V inspect gw-run world world_clock` を打つ。`{"now": 3, ...}` のまま。

## Gotchas

- 世界が終わった run は、`the world has ended` と断られる。選べない失敗が続いて止まった run (`outcome: CHOOSING_KEPT_FAILING`、`exit=1`) は続きから回せる (D2433)
- 巡りの途中で落ちた run は開き直さない (#2346)。前の run の `trace.jsonl` の `run_end` に `stopped_as` があるかを先に確かめる。落ちた run には無い。`exit` の値では見分けられない
- 再開に使えるのは、同じシナリオの中身で開いた世界だけ。シナリオを書き換えたあとに古い run を再開すると、`scenario_hash` が違うので止まる。これは正しい動作
- 表の形の版 (`storage_version`) が変わる変更のあとも、古い run は開けずに止まる
- `MAX_WORLD_TICKS` は、通算の巡りではなく、この run で回す巡りの数
