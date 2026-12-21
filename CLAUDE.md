# CLAUDE.md

このファイルは Claude Code (claude.ai/code) がこのリポジトリで作業する際の指針です。

## 重要: 設計判断・思想集

新機能を実装する前に必ず参照してください。

- **[docs/design_decisions.md](docs/design_decisions.md)** — 過去の実験で生まれた個別の設計判断 (プレフィックスキャッシュ不変 / 詰み回避 / ラベルから名前への切替 / 静かな失敗の構造的対処 / エージェントごとの待ち時間タイマー など)
- **[docs/agent_design_principles.md](docs/agent_design_principles.md)** — 「ゲーム内で生きる AI エージェント」を作る上位方針 (疎結合 / 観測駆動 / 質感優先 / 自己の継続性 / 失敗の質感 / 静かな失敗の回避 / 他者からの可視性 / 協調を促すと固まる圧力も上がる)
- **[docs/working_habits_that_actually_hold.md](docs/working_habits_that_actually_hold.md)** — 対策が実際に機能する形 (判断を挟むと壊れる / 検査が狙ったものを見ていない / 一次情報に当たらない)。**同じ失敗を繰り返したときに読む**

必要なときに読む資料:

- [docs/agents_reaching_past_the_world.md](docs/agents_reaching_past_the_world.md) — エージェントが世界に無い行為を試みた run の記録。それを直すかどうかを決めるときに読み、直さないと決めたら理由をここに残す
- [docs/trace_observability_review.md](docs/trace_observability_review.md) — 新しい実験機能を足すときの、trace の観測性の見方

「なぜこの形になっているか」を理解せずに変更すると過去に解決した問題が再発します。新しい設計判断は `docs/design_decisions/D<issue番号>.md` に、1件1ファイルで作成してください。同じIssueで複数ある場合は `D1448-2.md` のように分け、見出しのIDもファイル名に合わせます。並行するPRが同じファイルの末尾へ追記して競合するのを防ぐため、共有索引の `docs/design_decisions.md` は新規追加時に変更しません。既存の判断を更新する場合はその個別ファイルを編集します。詳細は [設計判断の追加・更新方法](docs/design_decisions.md) を参照してください。

## 実験の進め方

実験は `make experiment` を入口にします。実験条件を後から復元できるように、実験に意味を持つ設定は `data/experiment_profiles/*.json` または `EXPERIMENT_CONFIG` で渡す JSON に集約します。環境変数で実験フラグを直接渡さないでください。例外は `OPENAI_API_KEY` などの秘密情報だけです。

profile を指定せずに回した run は、新しい世界 (`game_world`) を、費用のかからないスタブで回します。実 LLM の run は、profile の名前を付けて回します (D2599)。費用がかかるので、1 本ごとにユーザーの承認を取ってから回します。1 本の承認は、次の 1 本の承認ではありません。

### run 前に決めること

- run id: `var/runs/...` に使う名前
- run の型: 探索 / 観察 / 比較
- profile: `"world": "game_world"` と書いたものだけが回る。書いていない profile は、run を始めずに止まる (D2668)
  - 廃坑の山村の本命: `game_world_mine_v2_v41_thinking_capped` (実 LLM)
  - 観測所の点検の本命: `game_world_station_v2_v41_thinking_capped` (実 LLM)
  - スタブ: `smoke_stub_game_world` (既定)
- モデルと provider: 新しい profile を作るときや前回の run から日が空いたときは、[docs/llm_provider_selection.md](docs/llm_provider_selection.md) の手順で `tool_choice=required` が通るかなどを使う直前に確かめる。provider の対応状況は予告なく変わる
- scenario: profile 既定を使うか、`SCENARIO=...` で一時上書きするか
- 巡りの数: profile 既定を使うか、`MAX_WORLD_TICKS=...` で短くするか
- 見たい記録: 発火、効果判断に必要な値、未発火理由を、どのファイルで確認できるか

高コスト run の前には、スタブや短い `MAX_WORLD_TICKS` で、profile の読み込みと配線だけを先に確認します。新しいシナリオや仕掛けの組み合わせを初めて回す前は、`make fuzz-scenario SCENARIO=data/scenarios/<シナリオ>.yaml` で、でたらめに行動するスタブを多数のシードで回し、例外と内部番号の漏れが無いことを先に見ます (`docs/design_decisions.md` の D1557)。`SCENARIO` を省くと `mine_village_v2.yaml` を回します。新しい実験機能を追加した PR では [docs/trace_observability_review.md](docs/trace_observability_review.md) を参照してください。

### 標準コマンド

```bash
# 実 LLM を呼ばず、profile の読み込みと配線を確かめる (廃坑の山村、スタブ、3 巡り)。
make experiment

# 普段の本命観察 run。実 LLM を呼ぶ。profile 内の scenario / max_world_ticks を使う。
make experiment EXPERIMENT_PROFILE=game_world_mine_v2_v41_thinking_capped OUT=var/runs/<run_id>

# scenario だけ一時的に変える。profile ファイル自体は書き換えない。
make experiment SCENARIO=data/scenarios/station_drill_v2.yaml OUT=var/runs/<run_id>

# 巡りの数だけ短くする。この例も実 LLM を呼ぶ。
make experiment EXPERIMENT_PROFILE=game_world_mine_v2_v41_thinking_capped \
    MAX_WORLD_TICKS=5 \
    OUT=var/runs/<run_id>

# profile ではなく、明示した実験設定 JSON を使う。
make experiment EXPERIMENT_PROFILE= EXPERIMENT_CONFIG=path/to/experiment.json \
    OUT=var/runs/<run_id>

# 止めた run を、別の OUT で続きから回す。EXPERIMENT_PROFILE には前の run と同じ profile を書く。省くと、run を始めずに止まる。
# MAX_WORLD_TICKS は、この run で回す巡りの数。
# 前の OUT の world.sqlite と beings.sqlite を写して開く。巡りの途中で落ちた run は開き直さない (#2346)。
make experiment-resume-game-world EXPERIMENT_PROFILE=game_world_mine_v2_v41_thinking_capped \
    OUT=var/runs/<run_id>_resume \
    RESUME_FROM=var/runs/<run_id>
```

### run 後に確認すること

`OUT` 配下に少なくとも次が残ります。

- `experiment.config.source.json`: 入力した profile/config
- `experiment.config.resolved.json`: 解決済み設定、起動引数、scenario hash、git 情報
- `report.md`: run の概要
- `prompt_dataset/calls.jsonl`: エージェントに見せたプロンプトと、返ってきた行動の全文
- `prompt_dataset/turn_results.jsonl`: 選んだ行動がどうなったか (行えた、断られた理由、本人に出た文)。`llm_call_id` で `calls.jsonl` と結ぶ (D2672)
- `prompt_dataset/observations.jsonl`: 1 つの行為や出来事ごとに、誰にどの文が届いたか (D2672-4)
- `world.sqlite` / `beings.sqlite`: 終わりの世界と記憶。読み方は [docs/environment_model/design/persistence.md](docs/environment_model/design/persistence.md)
- `trace.jsonl`: run の始まりと終わり、書き起こしの呼び出しの費用

run 後はまず `experiment.config.resolved.json` を見て、意図した profile、scenario、巡りの数、git commit で動いたことを確認します。次に、run 前に決めた「見たい記録」が残っているかを確認します。残っていない run は、効果測定に使わず原因を切り分けます。プロンプトは `uv run python scripts/build_prompt_viewer.py <OUT>` で HTML にして読めます。

## セットアップとテスト実行

依存のインストール (uv で `.venv` に入れる。`uv.lock` と食い違えば止まる):

```bash
make dev-install   # CI と同じ依存。ふだんはこれ (uv sync --locked --extra dev --extra export)
make install       # ランタイム依存だけ。dev と export の extra は .venv から外れる
```

テストの実行 (このリポジトリは uv で回す):

```bash
uv run pytest                                      # 全テスト
uv run pytest tests/game_world/domain/sound -v     # 一部だけ
uv run pytest --cov=src --cov-report=term-missing  # カバレッジつき
# マーカー: -m unit | integration | slow | asyncio
# live_api は実 endpoint を叩くプローブ。通常の pytest と CI では選ばれず、-m live_api を明示したときだけ走る
```

1 テストあたり 15 秒の上限があり (pytest-timeout、`pytest.ini` の `timeout`)、超えたテストは名前を出して落ちます。上限は止まらないテストを止めるだけでなく、遅いテストを PR の CI で見つけるためのものです。値は CI で測った所要時間に余裕を持たせて決めました (#2185)。

- 新しいテストは上限の中で終わる形にする。run を丸ごと回さず、確かめたい部品を呼ぶ
- どうしても遅いテストだけ、`@pytest.mark.timeout(秒)` で個別の上限を付ける。値は CI で測った所要時間のおよそ 2 倍にし、なぜ遅くてよいかを PR の該当行のレビューコメントに書く。速くできるなら Issue にする
- `-m live_api` のテストは実 endpoint の応答を待つので、`tests/conftest.py` が、個別の上限の無いものに 120 秒の上限を付ける

`make test` / `make test-cov` も同じ pytest を叩く薄いラッパーです。テスト駆動の
進め方と「テストは仕様書」の書き方は後述の専用節を参照してください。

## アーキテクチャ

`src/ai_rpg_world/` は、役割ごとのパッケージに分かれています。

| パッケージ | 中身 |
|---|---|
| `game_world/` | ゲームの世界。規則、状態、知覚、シナリオの読み込み |
| `being/` | 経験を持つ主体。記憶と、1 手を選ぶ処理 |
| `play_session/` | 遊びの進行。巡りを回し、世界と Being をつなぐ |
| `experiment/` | run の組み立てと記録、LLM の呼び出し |
| `eventing/` | 集約の基底と、ドメインイベントを配る共通の部品 |
| `persistence/` | 集約の状態と JSON のあいだの変換の、共通の部品 |

`game_world`、`being`、`play_session` は、ドメイン駆動設計 (DDD) の層に分けています。

```
application/    ← ユースケース、ドメインイベントのハンドラ
domain/         ← 集約、値オブジェクト、宣言の型、リポジトリインタフェース
infrastructure/ ← 保存 (SQLite)、シナリオの読み込み、LLM での書き起こし
```

世界の設計は [環境のモデル](docs/environment_model/design/README.md) を参照してください。

`src/ai_rpg_world/` 直下の `domain/`、`application/`、`infrastructure/` は、古い世界のコードです。SNS と、SNS が使うものだけが残っています (#2668)。ここには新しいコードを足しません。上の 6 つのパッケージから import しないことは `tests/architecture/test_new_packages_do_not_use_the_old_ones.py` が見張ります。何が残っているかは [世界の現在の構成](docs/game/world_architecture.md) にあります。

### Bounded Context

`being`、`game_world`、`play_session` は、それぞれが Bounded Context です。互いに使ってよいものは `tests/architecture/` の `test_being_package_import_boundary.py`、`test_game_world_package_import_boundary.py`、`test_play_session_package_import_boundary.py` が見張ります。

- `being` は、環境 (ゲーム) のことを知りません。環境とやりとりするときは `being/contract` の型だけを使います。知り合い・目次つきのエピソード・メモ帳・短期記憶・人柄 (`Persona`)・居場所 (`BeingAttachment`。環境の識別子と表示の名前、D1928-2) を `being/domain` に持ちます
- `game_world` は、Being の中身を知りません。使ってよいのは `being/contract` だけです
- `play_session` は、世界と Being の両方を、決まった入口から呼びます。どの Being が世界のどの人を動かしているかは、`Cast` が持ちます

`BeingId` をキーに持つ保存先を足すときは、同じ PR で、run を止めて再開しても残るところまで配線します。記憶は `being/domain` の集約として作り、状態を値で返す `memento`、JSON との変換 (`being/infrastructure/persistence/` の `BEING_CODECS` に登録)、`BeingSession` のリポジトリの 3 つを揃えます。どれかを忘れると、`tests/architecture/test_every_being_aggregate_has_a_memento.py`、`test_every_being_aggregate_has_a_codec.py`、`test_every_being_kind_is_wired_to_the_session.py` のどれかが落ちます。集約にせず、サービスの属性などに記憶を持つと、どの検査も気づかず、再開したときに記憶が静かに途切れます。すでにある記憶の保存の形を変えるときは、その codec の `version` と保存先の `STORAGE_VERSION` を両方上げ、前の形で止めた run は、読み替えずに LLM を呼ぶ前に断ります (D2602、D2615、D2624)。

エージェントの 1 ターンの流れ:

1. `PlayRounds` が巡りを開き、行動できる人の中から、この巡りにターンの回る人を `TurnRounds` が決める
2. 世界が、その人の場面 (`DescribeScene`) と選べる操作 (`OfferActionChoices`) を渡す
3. Being の `ChooseAction` が、作業記憶 (`being/domain/working_memory.py`) からシステム / ユーザプロンプトを組み、LLM がツール呼び出しで 1 手を選ぶ。思い出す・目次を直すツールは Being の中で済み、世界には渡らない
4. `TakeChosenAction` が、選んだ 1 手を世界で行う。結果は `DescribeActionTaken` が本人向けの文にし、`ReceiveActionTaken` が本人の短期記憶に残す
5. 人には、世界のドメインイベントが観測に変換されて (`DeliverPerceptionOfCommittedEvents`) 短期記憶へ入る。行動を選んでいる途中の人の分は、ターンの終わりまで `TurnRounds` が預かる
6. `EndBeingTurn` が Being のターンを終える。短期記憶の範囲が埋まると、裏でいきさつとエピソードを書き起こす。残りの出来事のエピソードは、環境を離れるときに書く (`LeaveEnvironment`)
7. この巡りにターンの回る人が全員終えると、巡りを閉じて世界の時間を 1 tick 進める (`AcceptWorldTimePassage`)。途中で世界が終わったときは、時間は進まない

本命の run では、全員の場面を先に組んでから LLM を並べて呼び、返ってきた順に 4 以降を行う。詳細は `play_session/application/` の `play_rounds.py` と `beings_taking_turns.py`、`being/application/choose_action.py`。部品を組み立てる所は `experiment/infrastructure/game_world_play.py` の `GameWorldPlay`。

## コーディング規約

- Python 3.10 以上
- テストはパッケージ構造を `tests/` 配下に鏡写しで配置する (例: `tests/game_world/domain/value_object/test_gold.py`)
- 秘密情報は `.env` のみに置く (`.env.example` からコピー)。コミット禁止
- LLM クライアントは `litellm` 抽象を経由する
- 宣言の欄を足すときは、それを使う処理と、効くこと (届く・変わる) を見る試験を同じ PR に入れる。読み込むだけで世界の何も変えない欄を作らない。配線済みで、まだ使うシナリオが無いだけの欄はよい

### コメントは書かない

コメントは、コードのほかに保守するものを増やす。直されずに残ると、事実と違うことを書いたコメントになる。

- プロダクションのコードには、コメントも docstring も基本書かない。書くのは、コードから読み取れない why だけ
- コードを読めば分かることを言い換えない
- ほかのコードのことを書かない。どこから呼ばれるか、何の材料になるかは、コードが変わると嘘になる
- のちのためのメモ (TODO、「〜の段階で足す」「今後〜する」) を書かない。やることは Issue に書く
- 触ったファイルに、この決まりに合わないコメントがあれば消す
- テストのドックストリングは、下の「テストは仕様書」に従って書く

### ドメインモデルは振る舞いで設計する (tell, don't ask)

- 規則は、それを持つ集約・値オブジェクトのメソッドに置く。application 層は値を取り出して判断せず、頼むだけにする
- application 層に次の形が出たら、ドメインに振る舞いが足りない目印として見直す: ドメインの値を取り出して分岐する、`isinstance` で型を見分ける、規則を自由関数で外から当てる
- ドメインの状態を application のサービスの属性 (dict など) に持たない。持つなら集約に入れ、保存 (memento と JSON の変換) まで配線する
- 新しく足す集約と、この節に沿って作り直す集約は、ID を持ち中身が変わるものとして作る:
  - 集約は自分の ID を持ち、状態を変える操作で自分の中身を書き換える
  - 状態を変える操作は値を返さない。外したもの・起きたことを伝えたいときは、返さずにドメインイベントとしてためる。読むだけの問い合わせとファクトリは値を返してよい
  - ID を持つ集約を値の変わらない形 (frozen dataclass) で作らない。値オブジェクト・ドメインイベント・memento の中身は値の変わらない形でよい
- 新しく足す型と、この節に沿って作り直す型は、ドメインの言葉で名前を付ける。このリポジトリで別の意味を持つ語 (Event はドメインイベントと trace が使っている。Entry、Record も同じ) と重ねない。名前は、それだけを見て何の役割の何かが分かるようにする。ほかの場所で単独で出てきても、呼び出されている形で出てきても、意味が通るようにする。処理の段階や番号 (phase_a など) で名前を付けない。既存の名前は、作り直すついででなければ改名しない
- 新しく足す、またはこの節に沿って作り直す application 層 (`being/application` を含む) のユースケースは、ドメインでしていることを動詞句で名前にする (例: `AddEpisodesToMemory`、`AcceptWorldTimePassage`)。ユースケースは application 層で 1 つの操作を受け持つクラスで、ドメインサービス・リポジトリは含まない。ハンドラの名前は次の節に従う。ユースケースの名前に Service・Manager・Keeper・StageService のような中身を言わない語を付けない。保存の言葉 (save、load) は、保存先 (リポジトリ、SQLite のファイル) への読み書きにだけ使う
- 新しい集約・値オブジェクトを足す PR では、自己レビューでこの節を見る
- `game_world/application` に、ドメインの型の isinstance・match、None の分岐、知覚の値の組み立て、値を取り出しての比較が入ると、`tests/architecture/test_game_world_application_keeps_rules_in_domain.py` が落ちる。ドメインに問うて分岐する手順は見ないので、レビューで見る

### コマンド・ユースケース・ドメインイベント・ハンドラ

新しく足す処理と、作り直す処理は、次の 4 つに分けて組み立てる。

| 種類 | 何か | 名前 | 例 |
|---|---|---|---|
| コマンド | 外からの要求を表す、値の変わらないクラス。要求は通るとは限らない | ユースケースの名前 + `Command` | `EndBeingTurnCommand` |
| ユースケース | コマンドを受けて、集約を順に呼ぶ進行役。規則は持たない | 動詞句 | `EndBeingTurn` |
| ドメインイベント | 集約の中身が変わったときに、集約の中で起きた事実 | 主語 + 起きたこと + `Event` | `ShortTermMemoryRangeFilledEvent` |
| ハンドラ | ドメインイベントを受けて動くユースケース | 何をするか + `Handler` | `WriteBackstoryHandler` |

- ユースケースには 2 種類ある。外から呼ぶもの (ターンを進める処理が呼ぶ `EndBeingTurn` など) と、ドメインイベントで動くもの (ハンドラ)
- ユースケースは、コマンドを 1 つ受け取る。コマンドを断るときは、集約がドメイン例外を投げる。そのときドメインイベントは出さない
- ドメインイベントの名前には、ドメインの言葉で、起きた事実を書く。何をした集約かが分かるように主語を書く。頼みごと (「〜を頼んだ」「〜してほしい」) は名前にしない。頼みごとはコマンドになる
- 1 つの要求を果たすための手順は、ユースケースが複数の集約を順に呼んでよい。ある集約が変わったことへの反応 (範囲が埋まったので、いきさつを書き起こす、など) は、ドメインイベントを受けたハンドラに任せる。こうすると、反応を足すたびにユースケースを書き換えずに済む
- 手順に置くかハンドラに置くかは、次で見分ける。その処理が無いと要求そのものが果たせず、順番が結果を変えるものは、ユースケースの手順に置く。処理が無くても要求は果たせるが、世界の別の部分が追いつかないものは、ハンドラに置く。ハンドラの実行順に結果が左右される処理は、ハンドラにしない
  - 例: 時間を 1 つ進めるときの「時計を進める → 移動を進める → 身体の時間を進める → 死んだ人の結末を決める → 出来事と反応を起こす → 終わりを判定する」は、`AcceptWorldTimePassage` が 1 つの確定の中で順に行う。出来事の条件 (籠が上がったとき乗り場にいる、など) は移動を進めたあとの居場所で確かめる必要があり、順番が結果を決めるため。死んだ人の結末も、同じ確定の中で終わりの判定が読むので、手順に置く (D2512)。「モンスターが死んだら持ち物を落とす」は、死んだことへの反応なのでハンドラに置く (`DropMonsterLootHandler`)
- ハンドラは薄くする。ドメインイベントから値を取り出してコマンドを作り、ユースケースを呼ぶだけにする。規則は集約に置く
- ハンドラは、元の変更が確定したあとに、自分の巻き戻しの範囲で動く。原因と同時に確定しなければならない反応は、ハンドラにしない。同じ集約の操作か、同じユースケースの手順に入れる。確定の前にハンドラを動かしたくなったら、1 つの事実が別々の集約に分かれていないかを疑う (#1964)
- 同じイベントを受けるハンドラは、互いの順番に頼らない。順番が要るなら 1 つにまとめるか、前のハンドラが出すイベントを次が受ける
- ハンドラは `eventing` の `EventHandler` を継承し、`handlers/` に置く (ゲームは `application/<領域>/handlers/`、Being は `being/application/handlers/`)
- ハンドラは、作った PR で run の配線 (`src/ai_rpg_world/experiment/infrastructure/game_world_play.py` の `GameWorldPlay`) に登録する。登録しないハンドラは作らない。登録は `tests/experiment/infrastructure/test_game_world_play_registers_every_handler.py` が見張る (D2440)
- 外から呼ぶユースケースは、作った PR で run から使う。試験からしか呼ばないユースケースは作らない。game_world・being・play_session の application で同じファイルに `X` と `XCommand` があるクラス `X` は、`src` の自分のモジュールの外のコードに名前が出ることを `tests/architecture/test_every_use_case_is_used_outside_its_module.py` が見張る (D2449)
- 確定した出来事の受け手 (`CommittedEventsReceiver` の形の `receive` を持つクラス) は、作った PR で `GameWorldPlay` の `CommittedEventsDistributor.register_receiver` に渡す。`tests/experiment/infrastructure/test_game_world_play_registers_every_receiver.py` が見張る (D2449)

### ドメイン層では組み込み例外ではなくドメイン例外を投げる

`domain/` 配下のバリデーション・不変条件違反では `ValueError` などの組み込み例外ではなく、そのパッケージのドメイン例外を投げてください。

| パッケージ | 例外の置き場所 | 基底 |
|---|---|---|
| `game_world` | `game_world/domain/exception/<話題>_exception.py` | `GameWorldDomainException` |
| `being` | `being/domain/being_exceptions.py` | `BeingDomainException` |
| `play_session` | `play_session/domain/play_session_exception.py` | `PlaySessionDomainException` |

- 例外には `error_code` 属性を持たせる (例: `GAME_WORLD.TICK_ORDER`)
- `game_world` では、エージェントの行為などを世界が断るときの例外だけを、`WorldRefusal` から継承する。印の無いドメイン例外は、コードや設計の誤りとして run を止める (D2081)
- 新しいエラーケースは、まず既存ファイルに新しい例外クラスを追加してから値オブジェクトや集約で使う
- `application/` 層・`infrastructure/` 層では組み込み例外 (`ValueError` / `TypeError`) も許容する (引数チェック等)

参考: `src/ai_rpg_world/game_world/domain/exception/game_world_exception.py`

## テスト駆動開発と「テストは仕様書」

### 進め方

t_wada さんの研修で紹介されている手順を基本にします。「テストリスト」を作って 1 つずつ消化していくのが核です。

1. **テストリストを作る**: 押さえておきたいテストシナリオを洗い出し、TODO リストとして書く (PR の本文や作業ノートに残す)
2. **ひとつだけ選ぶ**: リストから 1 件選び、実際に・具体的に・実行可能なテストコードに翻訳する。実行して **失敗する** ことを確認する (Red)
3. **最小の実装で通す**: プロダクトコードを変更して、いま書いたテストとそれまでに書いた全テストを **成功させる** (Green)。先回りして他のケースを実装しない。途中で気づいた新たな観点はテストリストに追加する
4. **リファクタリング**: テストが通ったまま、重複を消し命名や構造を整える。挙動は変えない (Refactor)
5. **繰り返す**: テストリストが空になるまでステップ 2 に戻る

1 サイクル 1 振る舞いを徹底し、複数の振る舞いを 1 つのテストに詰め込まないでください。テストリストは「考えながら作業する」ための道具です。完璧に最初から埋める必要はなく、Green の過程で気づいたら追記してください。

厳密に一歩ずつやるかは状況次第ですが、考え方として「先にリストを作る」「ひとつだけに集中する」「気づきはリストに戻す」を守ります。

### テストは仕様書

テストの第一の役割は「数年後に読んだ人が、テスト本体を追わなくても、ドックストリングだけで仕様を把握できる」ことです。

**望ましい書き方**:

- メソッド: 入力条件と期待される結果が分かる形で具体的に書く
  - 例: `"""持っている額より多く引くと InsufficientGoldException を投げる。"""`
  - 例: `"""エピソードが 1 件も無いとき、【思い出せる出来事】は見出しを残したまま「(まだ無い)」と prompt に出る。"""`
- クラス: 対象クラスのうち、このクラスでテストする観点を 1 文で書く
  - 例: `"""WorldEnding.admit_change が、終わる前の世界への変化は通し、終わったあとの変化は断ることを保証する。"""`

**避けるべき書き方**:

- 何を保証しているのか分からない短い体言止め
  - NG: `"""WorldEnding.admit_change の判定挙動。"""` (「判定挙動」が何を指すのか不明)
  - NG: `"""エラーケース。"""`
- テスト名のオウム返し (`test_returns_none` に対して `"""returns_none。"""`)

テスト名 (`test_xxx`) は識別子なので英語の `snake_case` で書きます。日本語と英語を混ぜたテスト名 (例: `test_heading_を渡さないと_None_になる`) は読みづらく grep もしづらいので避けてください。仕様の説明はドックストリングに日本語で書きます。

## 文章の書き方

回答・ドキュメント・PR 本文・コミットメッセージなど人間に読ませる文章は日本語で書きます。

## コミットメッセージ

「なぜこの変更をしたか」を必ず本文に書きます。diff で分かる「何を変えたか」ではなく、「なぜ変えたか・なぜこの方法か」を残してください。

- 件名: Conventional Commits 形式 (`feat:`, `fix:`, `refactor:` など)。50 文字以内、動詞始まり (例: `fix: Safari でログインリダイレクトが動くよう修正`)
- 本文: 解決したかった問題、検討した代替案と却下理由、副作用や注意点、関連 issue 番号
- `update` / `fix bug` / `修正` のような情報量ゼロの件名は禁止

## PR ワークフロー

- マージ前に PR を必ず作る (`gh pr create`)
- 1 PR = 1 つの目的。バグ修正とリファクタリングを混ぜない
- 目安: 200〜400 行、10 ファイル前後。レビュアーが 30 分で読み切れるサイズ
- リファクタリングと機能追加、DB スキーマ変更とアプリコード変更は分けて積む
- 本文にはテストの実施根拠 (通ったテスト名や件数) を載せる
- 1 つの場面のためだけの型、欄、分岐、例外をロジックに入れない。全シナリオに渡る文 (例文と `data/scenarios/common/` を含む) も、1 つのシナリオを前提に書かない (D2621)。PR を作る前に `python3 scripts/pr_additions.py list` を回し、出た項目の理由を本文の「足したもの」に書く。レビュー役が差分と照らす ([docs/scenario_free_rule_review.md](docs/scenario_free_rule_review.md))
- PR のレビューは専用のレビュー役が行う。実装役は自分で差分を読み、サブエージェントでのレビューはしない
- 記憶まわりを並行して作るときは `docs/memory_system/memory_feature_workflow.md` の手順に従う (git worktree で並行作業)

### タイトル・本文の書き方

PR タイトルと本文は、コードを読まずに「**この PR で何ができるようになるか**」「なぜ要るか」が一読で分かることを最優先にしてください。

**タイトル**:

- 「何ができるようになるか」を素直な日本語で書く。`feat: <日本語の主旨>` 形式を推奨
- 専門用語の英語をそのまま並べない (NG: `feat: cross-instance interaction の domain primitive`)
- 一読で分からない英語概念は日本語に置き換える

**本文の構成 (基本)**:

「なぜ」「何を」「設計判断」「試験」「試験計画」「マージ後の予定」

- 「なぜ」は「現状で書けないこと」「先送りすると何が困るか」を具体例で示す
- コード識別子・API 名・enum 値・既存技術用語はコード上の実名 (英語) のまま残す。翻訳すると grep が崩れて検索性が下がる
- 初出の英語業界用語は日本語の説明を添える (例: 「基盤機能 (primitive)」「静かな失敗 (silent failure)」)
- 複数の PR で繰り返し使う概念には日本語の訳語を一貫させる (例: 「使う側 / 使われる側」)
