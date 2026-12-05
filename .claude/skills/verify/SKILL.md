---
name: verify
description: llm-rpg の実験 run (`make experiment`) を実際に回し、エージェントに見えたプロンプト・選んだ行動・世界の終わりの状態を証拠として残して、変更が本当に効いているかを確かめる。新しい世界 (game_world) と古い世界の両方、途中からの再開、実 LLM の短い run を扱う。プロンプトの文面・ツール・世界の規則・記憶・run の配線を変えたあと、テストの緑だけでなく本物の run で確かめたいときに使う。
---

# llm-rpg を実際に回して確かめる

この repo の利用者が触るのは CLI だけです。`make experiment` で profile を指定して run を回し、`OUT` に残る `report.md`・`prompt_dataset/calls.jsonl`・`world.sqlite` などを読みます。ゲームの中を動くのは LLM のエージェントで、人がゲームを操作する画面はありません。`presentation/spot_graph_game/` の FastAPI サーバは古い世界の入口で、実験では使いません。

確かめ方は、run を回して、エージェントに届いた文面と、世界に残った状態を読むことです。テスト専用の入口や内部の setter は使いません。

すべての操作は `.claude/skills/verify/bin/verify` から行います (以下 `V=.claude/skills/verify/bin/verify`)。証拠は `var/verify/<ID>/` に残ります。`var/` は gitignore 済みです。

機能ごとの手順は [features/README.md](features/README.md) にあります。先に索引を読んでください。

## Launch

サーバは無く、run は 1 回で終わる処理です。起動とは、依存を揃えて run を 1 本回すことを指します。

```bash
make dev-install                                   # .venv が uv.lock とずれているときだけ
V=.claude/skills/verify/bin/verify
$V run <ID> smoke_stub_game_world                  # 新しい世界、スタブ、3 巡り。6 秒ほど
$V run <ID> smoke_stub_game_world MAX_WORLD_TICKS=1
$V run <ID> smoke_stub                             # 古い世界、スタブ、2 tick。trace.html も出る
$V run <ID> path/to/experiment.json                # 自分で作った設定 JSON
```

- `run` は `make experiment ... OUT=var/verify/<ID>` を呼びます。追加の `KEY=VALUE` は make 変数として渡ります (`MAX_WORLD_TICKS`、`SCENARIO` など)
- 終わりの合図は、出力の最後の `[done] outcome=... last_tick=N` と `exit=0` です。`exit` が 0 でなければ run は失敗です
- 同じ `<ID>` は二度使えません。証拠の上書きを防ぐためです
- 実験のフラグは環境変数で渡せません。runner は profile か設定 JSON の `runtime_config` だけを読みます。フラグを変えたいときは、profile を `var/verify/_cfg/<名前>.json` に写して書き換え、そのパスを渡します (`.json` で終わるパスは `EXPERIMENT_CONFIG` として渡ります)
- `LLM_CLIENT` が `stub` 以外の profile は、`--real` を付けない限り断られます。実 LLM はお金がかかるので、1 本ごとにユーザーの承認を取ってから `--real` を付けます。キーは `with-openrouter-key` が 1Password から読んで入れます

## Doctor

おかしいと思ったら、最初にこれを回します。読むだけで、何も書きません。

```bash
$V doctor [PROFILE|CONFIG.json]
```

確かめる項目は次のとおりです。

- git の commit とブランチ、作業ツリーに未コミットの変更があるか (dirty)
- `.venv` が `uv.lock` と合っているか
- profile があるか、`LLM_CLIENT` は何か、どちらの世界か
- 実 LLM の profile なら、キーを入れるラッパーがあるか
- `var/verify/*/run.pid` のうち、まだ動いている run

最後の行が `doctor: OK` なら回してかまいません。

## Drive

run の中身を読むのは `inspect` です。

```bash
$V inspect <ID> summary                       # 設定・commit・report の冒頭・trace の種類・全呼び出しの行動
$V inspect <ID> prompt --who ミオ --index 0   # その人に届いた user プロンプトの全文 (index は -1 で最後)
$V inspect <ID> grep-prompt '【メモ】'         # 文字列を含む user プロンプトの数。0 件なら終了コード 1
$V inspect <ID> world                         # world.sqlite にある集約の種類の一覧
$V inspect <ID> world world_clock whereabouts # その種類の集約の JSON
```

- 新しい世界の `trace.jsonl` には `run_start` と `run_end` しか入りません。エージェントが見たもの、選んだものは `prompt_dataset/calls.jsonl` を、終わりの状態は `world.sqlite` と `beings.sqlite` を読みます。表の形は `docs/environment_model/design/persistence.md` にあります
- `smoke_stub_game_world` のスタブは、毎ターンふつうの声で「ふむ」と言うだけです。移動・拾う・メモなど、エージェントの選択で動く機能は、スタブでは「選べる操作としてプロンプトに出るか」までしか確かめられません。実行の結果まで確かめるには実 LLM の run が要ります ([features/real-llm-run.md](features/real-llm-run.md))
- 古い世界の run には、`trace.jsonl` に細かいイベントがあり、`trace.html`・`viewer.html`・`timeline.html`・`prompt.html` も出ます

## Evidence

証拠は `var/verify/<ID>/` に残ります。

- `verify.console.log`: 実行したコマンドの出力と終了コード
- `experiment.config.resolved.json`: 実際に使われた profile、シナリオとその hash、tick 数、git commit と dirty
- `report.md`、`trace.jsonl`、`prompt_dataset/`、`world.sqlite`、`beings.sqlite` (新しい世界)、`*.html` (古い世界)

証拠として扱う基準は次のとおりです。

- まず `summary` の 1〜3 行目で、意図した profile・世界・commit で回ったかを見ます。dirty=True なら、未コミットの変更込みで回っています
- 行動と結果を対にして見ます。誰かの行動 (calls の `output`) と、その結果が次の巡りで誰のプロンプトに出たか (`grep-prompt`)、または `world.sqlite` の状態がどう変わったか
- 見たいものがプロンプトに出たと言うには、`prompt` で全文を貼ります。説明で済ませません
- 何かが「起きない」ことを示すときは、起きる条件が揃った run で 0 件であることを示します。条件が揃わない run の 0 件は証拠になりません
- 報告には ID、コマンド、`summary` の該当行を添えます

## Cleanup

```bash
$V cleanup <ID>
```

- `run.pid` に残った run があれば、その process group だけを止めます。プロセス名で kill しません
- 証拠は消しません
- `var/verify/_cfg/` に作った設定 JSON は、どの run がどの設定で回ったかの証拠なので残します
- 証拠そのものが要らなくなったら、`ls var/verify/<ID>` で中身を確かめてから、そのディレクトリだけを消します

## 並べて回す

run の状態はすべて `OUT` の下にあります。`<ID>` を変えれば、同時に何本回しても互いに混ざりません。実 LLM の run は provider の上限があるので、同時に回すのは 1 本にします。
