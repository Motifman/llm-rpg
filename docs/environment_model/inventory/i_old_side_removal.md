# 古い側のコードを消すときの一覧

古い世界のコード (`src/ai_rpg_world/` の `domain`、`application`、`infrastructure`、`presentation`。以下「古い側」) を消すとき (#2236) の、消すもの・直すもの・残すものと、消す順番。順 1〜9 は消し終えた (#2668、#2747)。消したものの戻し方は「順 8 と 9 で消したもの」の「戻し方」にある。数は、消し始める前に調べたときのもの。

- 調べた版: origin/main `fe4546ee3` (2026-12-20)。make のターゲットと文書は、`make experiment` の既定を替えた #2614 のあとの形で書いた
- 古い側は 1,198 ファイル、約 16.0 万行。新しい側 (それ以外のパッケージ) から古い側への import は 0 件で、`tests/architecture/test_new_packages_do_not_use_the_old_ones.py` が見張っている
- 古い側のフォルダごとの扱いは #2236 で決まっている。SNS は新しい世界へ移し、ほかは消す。SNS のつなぎ方はまだ決まっていない

## 1. 先に分かったこと

- モジュール単位で見ると、古い側の import に大きな循環は無い (いちばん大きいもので 9 ファイル)。使う側から消せば、1 本の PR を好きな大きさに切れる。パッケージ単位で切ろうとすると、`application` と `infrastructure` の 662 ファイルが 1 つの塊になる
- SNS に手を付けず、どうするかも決めないままでも、772 ファイル・12.1 万行を消せる (3 の 1〜7)
- SNS の本体は 109 ファイル・1.3 万行。そのままだと、ほかに 317 ファイル・2.5 万行を道連れに残す。`in_memory_data_store.py` と、パッケージの `__init__.py` がほとんどの領域を読み込むため。この 2 か所を直すと、道連れは 38 ファイル・6,800 行に減る
- 古い世界の run や道具から今も使われていないものが、135 ファイル・1.5 万行ある (SNS と、SNS が要るものを除く)。`quest`、`guild`、`shop`、`skill` の保存先やサービスなど。古い世界の run に触れずに消せる

## 2. 消し始める前に要るもの

| 要るもの | 理由 |
|---|---|
| 無人島の移し替えが終わっている (#2598) | 旧シナリオのうち、移す途中なのはこれだけ。`survival_island_v5_coop.yaml` は場所と道だけ入っている。古い世界を消すと、元の体験を回して比べられなくなる |
| 古い世界の run をもう回さない、というオーナーの確認 | 順 2 で入口が無くなる |
| 消す直前の main にタグを付ける | 古い世界を回す必要が出たときに、そこへ戻れる |

順 1 (使われていないもの) だけは、3 つを待たずに始められる。

**この案は、#2236 の決定を 1 つ変える提案でもある。** [#2236 の 2026-12-05 のコメント](https://github.com/Motifman/llm-rpg/issues/2236#issuecomment-7419239088)は、「sns を新しい世界へ移す」ことも、古いコードを消す前の条件に挙げている。順 1〜7 は SNS の本体に触れないので、SNS を移す前に進めたい。始める前に、それでよいかをオーナーに確かめる。認められなければ、SNS を移してから順 1 を始める。

## 3. 消す順番の案

各行が 1 本の区切り。上から順に消す。使う側から消すので、どこで止めても残りは動く。

| 順 | 消すもの | src | 関係する試験 | SNS をどうするかの決定 |
|---|---|---|---|---|
| 1 | 今も使われていないもの | 135 ファイル、15,080 行 | 93 ファイル | 待たない |
| 2 | 古い世界の入口。`presentation`、古い世界だけの scripts と make のターゲット、profile、`demos/escape_game`、`demos/survival_island` | 19 ファイル、2,254 行 | 84 ファイル | 待たない |
| 3 | `application/world_runtime`、`infrastructure/services` | 8 ファイル、7,243 行 | 228 ファイル | 待たない |
| 4 | `application/llm` の大半、`application/intent`、`infrastructure/llm` | 114 ファイル、26,477 行 | 173 ファイル | 待たない |
| 5 | `application/being`、`observation`、`encounter`、`speech`、`domain/memory`、`domain/intent`、`domain/being` の半分 | 135 ファイル、16,530 行 | 96 ファイル | 待たない |
| 6 | `application/world_graph`、`trade`、`monster`、`player` ほか、`infrastructure/scenario`、`events`、SNS が使わない保存先、`application/trace` | 243 ファイル、42,433 行 | 218 ファイル | 待たない |
| 7 | `domain` のうち SNS が引き連れていないもの (`world_graph` の 82 ファイルほか) | 118 ファイル、11,375 行 | 87 ファイル | 待たない |
| 8 | SNS が引き連れて残ったもの。ここで古い側が空になる | 317 ファイル、25,251 行 | 7 のあとに残る試験のうち、SNS 以外 | 消すと決まった (2026-12-24)。済み |
| 9 | SNS の本体 | 109 ファイル、13,474 行 | 77 ファイル (うち 16 は順 1〜7 で一緒に消えるものも使う) | 消すと決まった (2026-12-24)。済み |
| 10 | 新しい側に残る、古い世界のためのもの (4-1)、依存ライブラリ、文書 | | | 一部済み。残りは判断を待つ |

「関係する試験」は、消すものを import しているファイルの数。前の順で数えたものは含めない。まるごと消すものと、直して残すものの両方が入る。

### 順 1 で消したもの

129 ファイル、14,455 行。試験は 93 ファイルのうち 66 ファイルを消し、15 ファイルを直して残し、12 ファイルはそのまま残した。対象が新しい世界にも要る決まりだった試験は無かった。

一覧の 135 ファイルのうち 6 ファイルは残した。残る対象の試験が使うため:

| 残したもの | 消す順 |
|---|---|
| `in_memory_spot_repository.py`、`in_memory_guild_repository.py`、`in_memory_quest_repository.py`、`in_memory_trade_command_repository_provider.py`、`in_memory_recent_trade_read_model_repository.py` | 順 6 (6-1) で消した |
| `unit_of_work_factory_impl.py` の `InMemoryUnitOfWorkFactory` (環境変数で SQLite に切り替える関数は消した) | SNS の試験が使うので、SNS と一緒 |

### 1 本が大きいとき

順 3〜7 は、消すだけでも 1 本が大きい。さらに切るときは、使われていないモジュールから順に取る。決まりは「残るファイルのどれからも import されていないファイルだけを消す」。たとえば順 4 は、ツールを実行する部分 (`services/executors`)、プロンプトの組み立て、配線 (`wiring`) の順に切れないかをまず見る。

### 各 PR で一緒にすること

- 消すファイルを import している試験を、消すか直す
- `pyproject.toml` の mypy の `files` から、空になったフォルダを外す。外さないと mypy が止まる
- `.ci_test_file_seconds.json` は、消した試験のファイルの行が残っても動く。順 7 のあとに測り直した (D2660)
- 試験どうしの借りも切る。消す試験の補助の関数を、残る試験が借りていたら、先に `tests/support/` へ出す

### 順 2 で消したもの

`presentation` の 19 ファイル、古い世界だけの scripts 22 本と `jev_rescue_control_labels.json`、profile など 19 本、`demos/escape_game`、`demos/survival_island`、`docs/old_world_runs.md`、`docs/trace_viewer_spec.md`、`docs/demos/two_agent_world_issue.md`、依存の `fastapi` と `uvicorn`。

- 分析の道具は残した。`check_prompt_dataset`、`export_prompt_dataset`、`build_run_index` は、新しい世界の run だけを読む形に作り直した (#2684)。`trace-analysis` スキルと `tests/skills/trace_analysis` は、#2672 で作り直してから、古い分を消す
- マップの検査 (`validate_spot_map`、`render_spot_map`、`check_mine_village_map`) は消した。YAML のシナリオの検査は #2673
- `tests/support/old_world_session.py` を足した。残る古い側のコードの試験が、消した `GameRuntimeManager` の代わりに、古い世界の 1 回分を組み立てるために使う。使う試験はどれも `world_runtime` を通るので、順 3 で消した

直したもの:

- `scripts/run_scenario_experiment.py`: `run_game_world_experiment.py` と 1 つにした
- `scripts/fuzz_scenario_with_random_agents.py`: JSON のシナリオを回す経路を外す (D2431)
- `"world"` の無い profile を渡したとき、古い世界だったことを言って止める
- `Makefile`: `experiment-with-snapshot`、`experiment-resume`、`experiment-publish`、`experiment-survival`、`experiment-survival-coop`、`build-trace-viewer` を消し、`experiment` から `PUBLISH` と `SNAPSHOT_*` を外す。これらのターゲットだけが使う変数 (`OLD_WORLD_PROFILE_HINT`、`SURVIVAL_*`、`COOP_*`) と、help の「古い世界だけ」の行も消す。`WRITTEN_EXPERIMENT_PROFILE` と `stop_unless_profile_is_written` は、新しい世界の `experiment-resume-game-world` も使うので残す

### 順 3 で消したもの

`application/world_runtime` と `infrastructure/services` の 8 ファイル、7,243 行。古い世界を組み立てて回すものは、これで無くなった。順 4〜7 のコードは、それぞれの試験だけが使う。

- 試験は、`world_runtime` に届くものを関数ごとに消した。1 つのファイルに、届くものと、残る古い側のコードやシナリオのデータを見るものが混ざっていれば、後のものを残した。見出しに `world_runtime` のことを書いたままのファイルも、中の試験は順 4〜7 の対象を見ている
- 時計の代わりに `InMemoryGameTimeProvider` だけを借りていた試験は残した。時計は `tests/support/game_time_provider_in_memory.py` へ移し、使う試験と一緒に 6-4 で消した
- `tests/support` の `old_world_session.py`、`prompt_baseline.py`、`ticks_without_rollback_copies.py`、`tests/` の直下の `judgment_helpers.py`、`runtime_config_helpers.py`、`trace_helpers.py`、`memory_turn_helpers.py`、比べる資料の `tests/fixtures/prompts` は、使う試験が無くなったので消した
- `tests/fixtures/scenarios` は残した。フォルダごと読むシナリオの読み込みの試験と一緒に、6-5 で消した

### 順 4 の分け方

LLM のターンとプロンプトは 113 ファイル、26,418 行あるので、使う側から 5 本に分けて消す。

| 本 | 消すもの | src |
|---|---|---|
| 4-1 (済み) | ターンの進行と配線。`services/world_llm_turn` (`types.py` を除く)、`application/llm/wiring`、`infrastructure/llm`、スタブとでたらめのクライアント | 28 ファイル、6,716 行 |
| 4-2 (済み) | プロンプトの組み立て | 18 ファイル、3,914 行 |
| 4-3 (済み) | ツールの実行 (`services/executors`)、`application/intent` | 19 ファイル、5,524 行 |
| 4-4 (済み) | 引数の解決、失敗と繰り返しの扱い | 25 ファイル、6,878 行 |
| 4-5 (済み) | `tool_catalog` と残り | 23 ファイル、3,368 行 |

`contracts`、`services/world_llm_turn/types.py`、`tool_constants.py`、`tool_exposure.py`、`services/market_board_text.py`、`services/unified_recent_event_store.py`、`services/world_vocabulary.py` は、順 5 と順 6 の対象が使うので残した。このうち `types.py` と `unified_recent_event_store.py` は順 5、`tool_exposure.py`・`market_board_text.py`・`world_vocabulary.py` と `contracts/interfaces.py` は 6-5 で消した。残りは SNS の `public_sns/prompt_projection.py` か、残る試験が使う。

4-1 では、残す試験が古いクライアントの組み立てを借りていた所を、新しい側の `LiteLLMClient.from_settings` に替えた。`test_llm_requests_and_records_stay_the_same.py` の、古い世界だけが渡していた引数を付ける場合は、`invoke` の引数を減らすとき (順 10) に一緒に消す。

### 順 5 の分け方

順 4 で空いたものも数え直し、使う側から 2 本に分けて消す。

| 本 | 消すもの | src |
|---|---|---|
| 5-1 (済み) | Being と世界の snapshot。`application/being`、`domain/being`、`infrastructure/repository` の Being の保存先 2 つ | 62 ファイル、8,034 行 |
| 5-2 (済み) | 観測、出会い、発話。`application` の `observation`・`encounter`・`speech`、`domain/memory`、`domain/intent` と、`application/llm` のうち順 4 で空いたもの | 80 ファイル、9,326 行 |

`application/being/acting_being.py`、`application/llm` の 9 ファイル、`application/observation` の 5 ファイルは、順 6 と SNS のコードが使うので残した。`acting_being.py` と 2 つの `contracts/interfaces.py` は、使い手が無くなった 6-5 で消した。パッケージの `__init__.py` も残す。

5-1 で、保存した snapshot を読むコードは無くなった。古い世界の run は、もう再開できない。新しい世界の再開は、`world.sqlite` と `beings.sqlite` を写して開く別の仕組みで、[persistence.md](../design/persistence.md) にある。

### 順 6 の分け方

数え直すと 239 ファイル、42,059 行。使う側から 5 本に分けて消す。

| 本 | 消すもの | src |
|---|---|---|
| 6-1 (済み) | 保存先と小さな領域。`infrastructure/repository` と `infrastructure/events` のうち SNS が使わないもの、`application` の `inventory`・`quest`・`shop`・`guild` と `world` の一部 | 73 ファイル、7,545 行 |
| 6-2 (済み) | 取引とモンスター、`application/world_graph` のうち tick ごとに動くもの (会議、同時操作、腐敗、反応、状態など)、`infrastructure/repository` の `in_memory_trade_repository.py` と `in_memory_player_inventory_repository.py` | 65 ファイル、10,277 行 |
| 6-3 (済み) | 行為と場面。`application/world_graph` のうち、操作、場面の組み立て、受け渡し、攻撃 | 19 ファイル、9,167 行 |
| 6-4 (済み) | 時間の進行と残り。`application` の `world_graph` の残り・`player`・`trace`・`observation`・`common`、`infrastructure/scenario` の `scenario_loader.py` と `parse_*.py`、`infrastructure/repository` の `in_memory_item_spec_repository.py`・`in_memory_player_status_repository.py`・`in_memory_player_profile_repository.py` | 66 ファイル、10,158 行 |
| 6-5 (済み) | シナリオの読み込みの残り (`infrastructure/scenario`)、`data/scenarios/*.json` の 19 本、`application/llm` の `tool_exposure.py` と `services`、`application/being`、`application/llm` と `application/observation` の `contracts/interfaces.py` | 25 ファイル、5,789 行 |

保存先を先に消せるのは、`src` に残るコードがどれも保存先を import しておらず、使い手が試験だけだったため。

次の 5 ファイルは、SNS の試験だけが使うので、SNS と一緒に残す: `application/common/event_delivery.py`、`infrastructure/events` の `__init__.py`・`command_event_dispatcher.py`・`sns_event_handler_registry.py`、`infrastructure/unit_of_work/unit_of_work_factory_impl.py`。

SNS の試験の補助 `tests/support/command_scope_stack.py` は、6-4 で消した `world_tick_failure_isolation.py` の型を借りていた。確定後に失敗した配送を補助が自分で控える形に直して残した。

### 順 7 の分け方

順 6 で空いたものも数え直すと 166 ファイル、15,103 行。SNS と新しい側のどちらからも届かないもの。使う側から 2 本に分けて消す。

| 本 | 消すもの | src |
|---|---|---|
| 7-1 (済み) | `domain/trade`、`domain/world_graph` が使わない `player`・`monster`・`shop`・`quest`・`skill`・`item`・`world`・`common` のコード、`application` の `world`・`world_graph` の残りと `common/interfaces.py` | 82 ファイル、5,832 行 |
| 7-2 (済み) | `domain/world_graph` のうち SNS が引き連れていないものと、それだけが使う `player_outcome_enum.py` | 84 ファイル、9,271 行 |

`domain/player`、`domain/monster`、`domain/world_graph` (33 ファイル) などの残りは、SNS が使う `in_memory_data_store.py` が読み込むので残る。

### 順 8 と 9 で消したもの

オーナーが 2026-12-24 に、SNS も一旦消すと決めた (#2747)。順 8 と 9 を 1 本にまとめたので、4-4 の切り分け (`in_memory_data_store.py`、`game_write_sqlite_schema.py` など) はしていない。

- `src/ai_rpg_world/` の `domain`、`application`、`infrastructure` の 373 ファイル、34,104 行。古い側は空になった
- 試験 233 ファイル (`tests/application`、`domain`、`infrastructure`、`demos`、`tests/support` の `command_scope_stack.py` と `player_status_examples.py`、`tests/architecture` の古い側を見張る 15 本)。`test_legacy_*`、`test_*_removed`、`test_*_removal`、`test_*_elimination` は、どれも古い側のパスや型があるかだけを見ていた
- `demos/sns` の 3 ファイル

新しい世界にも要る決まりを見ていた試験は 1 本だけで、残して移した。`src` に「【心の声】」の見出しが無いことを見る試験で、新しい世界の `recent_events_text.py` の「心の声:」の行にも効く (`tests/being/application/test_inner_thought_is_not_written_as_a_heading.py`)。

残す試験の借りは切った。`test_episode_index_revision_tool.py` は、古い関数が作っていた文を、そのまま書いた期待値と比べる形にした。`test_aggregate_root.py` は、古い集約の基底が新しい基底を継ぐことを見る 1 件を消した。

消す前 (origin/main `47825ff93`) と後で、廃坑の山村・観測所・無人島のスタブの run を同時に呼ぶ数 1 で回し、プロンプト、行動の結果、届いた観測が同じことを確かめた。違ったのは、乱数で決まるエピソードの呼び名と、それを含む文のハッシュだけ。

#### 戻し方

消したものは、この PR の直前の main の commit `47825ff93` から、消したときの形のまま戻せる。この commit は main の履歴に残る。

| もの | `47825ff93` の中の場所 |
|---|---|
| SNS のドメイン (投稿、返信、利用者、通知) | `src/ai_rpg_world/domain/sns/` (43 ファイル) |
| SNS のユースケース | `src/ai_rpg_world/application/social/` (51 ファイル) |
| SNS の保存先 | `src/ai_rpg_world/infrastructure/repository/` の `*sns*`、`*post*`、`*reply*`、`public_sns_*` と `infrastructure/social/` |
| 集約の基底、トランザクションの範囲 | `src/ai_rpg_world/domain/common/`、`application/common/`、`infrastructure/unit_of_work/` |
| SNS の試験とデモ | `tests/domain/sns/`、`tests/application/social/`、`tests/infrastructure/repository/`、`tests/infrastructure/events/`、`demos/sns/` |

```bash
git show 47825ff93:src/ai_rpg_world/domain/sns/aggregate/post_aggregate.py   # 1 ファイルを読む
git restore --source=47825ff93 -- src/ai_rpg_world/domain/sns                # フォルダごと作業ツリーへ戻す
```

タグ `before-old-world-removal` (`7541d3339`、GitHub にある) は、古い世界を消し始める前 (順 1 の前) の版。古い世界をまるごと見たいときに使う。SNS を戻す元にはしない。タグからフォルダごと戻すと、順 1〜7 で消したものまで戻り、タグのあとに足した `tests/infrastructure/events/test_sns_event_handler_registry.py` は無いため。

戻したコードは古い側の基底 (`domain/common` など) を使うので、そのままでは import できない。SNS が要るときは、2026-12-24 の決定どおり、`47825ff93` のコードを参考に新しい世界に合わせて作る。

### 順 10 で外したもの

使われていないことを 1 つずつ確かめてから外した (#2747)。外す前と後で、廃坑の山村・観測所・無人島のスタブの run のプロンプト、行動の結果、届いた観測が同じだった (違ったのは、乱数で決まるエピソードの呼び名と、それを含む文のハッシュだけ)。

- コード: 使われていない例外 2 つ (`BeingSnapshotIncompleteException`、`BeingSnapshotVersionException`)、`Being.move_to`、`WorkingMemory.with_scene`、`new_llm_call_id`、メモの理由の文 (`rejection_text`、`feedback_text` とそれだけが使う文。新しい世界は `unwritten_memo_text.py` で伝える)、保存先の `replace_all_by_being`、`MemoryTurnReader` (`MemoryTurnClock` にまとめた)、`EpisodesOnLeaving.awaited_until_turn`
- `scripted_action_choosing.py` は `tests/support/` へ移した
- profile の `snapshot_save`: 5 本の profile から外し、外した欄 (`_REMOVED_CONFIG_FIELDS`) に載せた。書かれていたら、黙って無視せずに断る
- 依存の `semantic-resolver`、`data/maps` の 4 つ、`.ci_test_file_seconds.json` の消した試験の行
- 文書: `docs/domain_events_sync_async_rules.md` を消し、`docs/game/world_architecture.md`、`docs/trace_format.md`、`.env.example`、CLAUDE.md を直した。古い側を見張る `tests/architecture/test_new_packages_do_not_use_the_old_ones.py` を消した

4-1 の表と違っていたこと: `ShortTermMemoryOldestTurnsDroppedEvent` には、今は受け手 (`ranges_forgotten_without_backstory.py`) があるので残す。`aux_llm_call.py` の `question_names` は使われていないが、trace の `game_world.aux_llm_call` に空のまま書かれている。

次のものは、保存の形・プロンプト・trace が変わるか、判断が割れるので、外していない:

| もの | 外さない理由 |
|---|---|
| `OldWorldPreformattedLine`、`lapse` と `Lapse`、`AcquaintanceRoster.meet` と `met_count` | 短期記憶と名簿の保存の形 (codec) が変わる。外すなら codec の `version` と `STORAGE_VERSION` を上げる |
| `Closing.warning` | 新しい世界で同じ手の警告を出すかを、#2700 で決める |
| `TYPED_JUDGMENT`、`question_names` | 新しい世界で Jev を使うかを決める。`question_names` は trace の形も変わる |
| `LiteLLMClient.invoke` の `session_id`、`call_phase`、`tool_choice` | `session_id` は、プレフィックスキャッシュのために送るかを決める (#2668)。要求の形が変わりうる |
| Being のユースケースの余分な `save` | 振る舞いが変わる |
| `being/infrastructure/in_memory_*.py` の 7 ファイルと `old_world/old_world_being_store.py` | 使うのは試験だけ。試験を SQLite の保存先に替えるか、`tests/support/` へ移すかを決める |
| 依存の `httpx`、`pydantic`、`anyio` | 自分のコードでは使わないが、`litellm` が使う。直接の指定が版を固めているので、外すと次に lock を作り直したときに版が動きうる |

## 4. 種類ごとの一覧

### 4-1. 新しい側に残る、古い世界のためのもの

古い側が空になったあとに消す。

| もの | 扱い |
|---|---|
| `being/infrastructure/old_world/` | 消す |
| `being/domain/old_world_preformatted_line.py` と、`short_term_memory.py`、`recent_events_text.py`、`short_term_memory_codec.py` の対応する分岐 | 消す |
| `being/infrastructure/in_memory_*.py` の 7 ファイル | 使うのは古い側だけ。Being の試験が使っているので、試験を SQLite の保存先に替えてから消す |
| `being_exceptions.py` の `BeingSnapshotIncompleteException`、`BeingSnapshotVersionException` | 消す |
| `memo_arguments.py` の `rejection_text`、`feedback_text` | `src` では使われていない (使っていた `memo_turn.py` は順 4 で消した)。Being の試験と一緒に消す |
| `working_memory.py` の `Closing.warning` と、`working_memory_text.py` の対応する行 | 同じ手を続けたときの警告。入れていたのは順 4 で消した `prompt_builder.py` だけ。新しい世界で警告を出すと決めたら使い、出さないなら Being の試験と一緒に消す |
| `working_memory.py` の `with_scene` | `src` では使われていない (使っていた `prompt_builder.py` は順 4 で消した)。Being の試験と一緒に消す |
| `aux_llm_call.py` の `TYPED_JUDGMENT` と `question_names` | Jev に問うた記録のためのもの。どちらも使われていない (読んでいた `aux_llm_call_trace_sink.py` は順 4 で消した)。新しい世界で Jev を使わないと決めたら消す |
| `prompt_dataset_capture.py` の `new_llm_call_id` | `src` では使われていない。消す |
| Being のユースケースの余分な `save` | 減らす (#2236 のコメント) |
| `LiteLLMClient.invoke` の `session_id`、`call_phase`、`tool_choice` | 新しい世界では固定か未使用。引数を減らす |
| profile の `snapshot_save` と、真なら断る `run_scenario_experiment.py` の検査 | 新しい世界は snapshot を使わない。4 つの profile から消し、検査も消す |
| `acquaintance.py` の `AcquaintanceRoster.meet` | `src` では使われていない (使っていた `player_acquaintances.py` は順 5 で消した)。新しい世界で名簿に載せるのは `introduce` と `hear_name_of` なので、会った回数は 1 より増えない。回数を数えないと決めたら、`met_count` と一緒に減らす |
| `being.py` の `Being.move_to`、`memory_turn_clock.py` の `MemoryTurnReader` | `src` では使われていない。Being の試験と一緒に消す |
| 記憶の保存先の `replace_all_by_being` | snapshot から戻すためのもの。`src` では使われていない。Being の試験の下ごしらえを替えてから消す |
| `short_term_memory.py` の `lapse` と `Lapse`、`recent_events_text.py` と `short_term_memory_codec.py` の対応する分岐 | 古い世界の、迷いと一瞬の空白の行。`src` では書く所が無い。消す |
| `short_term_memory.py` の `ShortTermMemoryOldestTurnsDroppedEvent` | 受け手が無い (trace に書いていた受け手は順 5 で消した)。記録に残すことを #2715 で扱っている |
| `write_episodes_on_leaving.py` の `EpisodesOnLeaving.awaited_until_turn` | `src` では読まれていない (読んでいた `player_episode_writing.py` は順 5 で消した)。Being の試験と一緒に消す |
| `being/infrastructure/scripted_action_choosing.py` | `src` では使われていない。使うのは Being と play_session の試験だけなので、`tests/` へ移す |

### 4-2. scripts

| 扱い | もの |
|---|---|
| 残す | `experiment_run_records`、`build_prompt_viewer`、`check_prompt_dataset`、`export_prompt_dataset`、`build_run_index`、`openrouter_ping`、`check_no_internal_hostnames.sh` |
| 直して残す | `run_scenario_experiment`、`fuzz_scenario_with_random_agents` (順 2) |
| 消した (順 2) | `replay_prompt_intervention`、`validate_spot_map`、`render_spot_map`、`check_mine_village_map`、`being_contract_unknown_report`、`being_snapshot_cli`、`build_trace_viewer`、`build_timeline_viewer`、`trace_to_html`、`_viewer_vendor`、`publish_experiment_gist`、`analyze_conversation_mixing`、`compare_slot_ablation`、`situation_recall_review`、`jev_*_demo` の 5 本と `jev_rescue_control_labels.json`、`compare_jev_candidate_table`、`run_candidate_table_pilot`、`run_jev_candidate_pilot` |

行動の流れを見るビューアと gist の公開は、新しい世界での代わりが無いまま消した (オーナーの決定)。

### 4-3. 試験

| 扱い | もの |
|---|---|
| 残す | `tests/game_world`、`being`、`play_session`、`eventing`、`persistence`、`experiment`、`docs` |
| 消す | `tests/application`、`domain`、`infrastructure`、`presentation`、`integration`、`demos`、`e2e` (SNS の分を除く)、`tests/fixtures` |
| 残す (`tests/` の直下と `tests/support`) | `conftest.py`、`event_handoff_helpers.py` (Being の試験 16 ファイルと play_session の試験の部品が使う)、`support/being_scope.py` (Being の 13 ファイルと play_session の部品)、`support/acquaintance_roster.py` (Being の 1 ファイル)。`being_scope.py` は `OldWorldBeingStore` とインメモリの保存先を使い、`acquaintance_roster.py` もインメモリの保存先を使うので、4-1 でそれらを消す前に SQLite の保存先に替える |
| 消した (`tests/` の直下と `tests/support`) | `support` の `command_scope_stack.py` と `player_status_examples.py` (順 8、9)。ほかは順 3、6-1、6-3、6-4 で消した |
| 残す (`tests/quality`) | `test_deepseek_v4_flash_0731_required_probe.py`。新しい側の `LiteLLMClient` だけを使う |
| 消した (`tests/quality`) | `-m quality` で回す `test_ambiguous_action_name_inventory.py`、番号をならす `_stable_ids.py` とその試験 (6-5)、`test_scenario_state_display_inventory.py` (6-4)、`test_jev_typed_judgment_probe.py` (順 4) |
| スキルと一緒に決める | `tests/skills/trace_analysis`。`trace-analysis` スキル (4-6) を消すなら消し、作り直すなら直す |
| 消した (`tests/architecture`、順 4 と順 8) | 古い側の一部を消したことを見張る試験: `test_legacy_*`、`test_*_removed`、`test_*_elimination`、`test_*_removal`、`test_prompt_path_convergence`、`test_runtime_path_capability_contracts` (最後の 2 つは順 4 で消した) |
| 消した (順 10) | `test_new_packages_do_not_use_the_old_ones.py`。古い側が空になるまで要った |

`-m quality` で回る試験が無くなったので、CI の `quality-goldens` の job と、`pytest.ini` の `quality` の marker も 6-5 で消した。

残す試験が、古い側のものを借りている所。消す前に直す:

| 試験 | 借りているもの | 直す時期 |
|---|---|---|
| `tests/being/application/test_episode_index_revision_tool.py`、`tests/eventing/test_aggregate_root.py` | `action_argument_classification`、`domain/common` の集約の基底 | 順 8 で直した |

### 4-4. SNS を残すときに切る所

2026-12-24 に SNS も消すと決まったので、この節の切り分けはしていない (順 8 と 9)。SNS を作り直すときの参考に残す。

SNS の本体は `domain/sns` (43 ファイル)、`application/social` (51)、`infrastructure/social` (1)、保存先 (14)。

| SNS が使っているもの | 切り方の見込み |
|---|---|
| `in_memory_data_store.py` | 全領域の入れ物を 1 クラスに持っている。SNS の分だけの入れ物に分ける |
| `game_write_sqlite_schema.py` (2,225 行) | 全領域の表の定義が 1 ファイルにある。SNS の表だけ取り出す |
| `domain/common`、`application/common`、`infrastructure/unit_of_work` | 集約とイベントの基底、トランザクションの範囲。新しい側の `eventing` と `persistence` に替える |
| `public_sns/prompt_projection.py` が使う `application/llm` と `application/observation` の型 | 古い世界のプロンプトへ出す部分。新しい世界につなぐなら作り直しになる |

`application/social/social_sqlite_wiring.py` は、順 1 のあと `src` のどこからも使われていない。使うのは `tests/application/social/test_social_sqlite_wiring.py` と `tests/infrastructure/test_sqlite_phase9_integration.py` だけ。

SNS をエージェントに見せていた部分 (`application/llm/services/executors/public_sns_executor.py`、`sns_executor.py`、`application/world_runtime/public_sns_wiring.py`、観測の `sns_formatter.py`) は、順 3〜5 で消える。新しい世界につなぐときの参考にするなら、履歴から読む。

#2236 で決まっているのは、SNS を新しい世界へ移し、そのあとで古い側を消すこと。それを変えるかどうかを、オーナーに決めてほしい:

| 選び方 | 今の決定との関係 |
|---|---|
| SNS を移してから、古い側を消し始める | 決定どおり |
| 順 1〜7 を先に進め、SNS は移す時期まで今の場所に残す | 消し始める前の条件を変える提案 |
| SNS も、いったん履歴に残して消す | 「移す」という決定そのものを変える提案 |

順 1〜7 の中身は、どれを選んでも変わらない。順 8 は、今の場所に残す場合だけ、先に上の表の所を切る。

### 4-5. profile、シナリオ、マップ

- 残す: `game_world_*` の 2 本、`smoke_stub_game_world*` の 2 本、`data/scenarios/*.yaml` の 4 本、`data/scenarios/common/`
- 消した (順 2): ほかの profile など 19 本 (run の profile 17 本と、`issue_1429_*` の実験の定義 2 本)
- 消した (6-5): `data/scenarios/*.json` の 19 本。中身はタグ `before-old-world-removal` から読める
- 消した (順 10): `data/maps/*.json` の 4 つ。コード、試験、文書から名前で参照されていなかった

### 4-6. 文書とスキル

| 扱い | もの |
|---|---|
| 消した (順 2) | `docs/old_world_runs.md` と、CLAUDE.md の「古い世界の run」。`docs/README.md`、`docs/running_scenarios.md`、`.env.example` からの参照と、`docs/running_scenarios.md` の JSON のシナリオの注意も外す |
| 消した (順 10) | `docs/domain_events_sync_async_rules.md`。表にある登録のうち、残っていたのは SNS のものだけだった |
| 直した (順 7 のあと) | CLAUDE.md の「アーキテクチャ」、ドメイン例外の参考先、`-m quality` の説明、消したクラスを使った例 |
| 直した (順 10) | `docs/game/world_architecture.md` (全体が古い世界の案内)、`docs/trace_format.md`、`.env.example` |
| 直す (古い側を消すのを待たずにできる) | `docs/trace_observability_review.md`。CLAUDE.md と PR のテンプレートから案内され、これからも使う。「発火・配信・表示」の節が、recipient strategy、formatter、`schedules_turn` という古い世界の仕組みで書かれているので、新しい世界の言葉 (ドメインイベント、刺激への翻訳と知覚、本人の観測とプロンプト) に書き直す |
| 作り直す (#2672) | `trace-analysis` スキル (古い trace の種類を読む) |
| 記録として残す | `docs/design_decisions/`、`docs/memory_system/`、`docs/experiments/`、`docs/quality_checks/` の過去の検証、`docs/test_audits/`、`docs/refactoring/`、`docs/refactor_plans/`、この `inventory/` |

### 4-7. demos と依存ライブラリ

- `demos/escape_game`、`demos/survival_island` は消した (順 2)。`demos/sns` は SNS と一緒に消した (順 9)
- 外した: `fastapi`、`uvicorn` (順 2)
- 外した: `semantic-resolver` (順 10)
- 確かめてから決める: `httpx`、`pydantic`、`anyio`。自分のコードでは古い側だけが使うが、`litellm` も使う

## 5. 確かめたことと、確かめていないこと

確かめたこと。リポジトリの写しを 7 つ作り、順 1 から順 7 までを、1 つずつ多く消して見た:

- 残った `src` の全モジュールを import して、失敗は 7 つとも 0 件
- mypy は 7 つとも 0 件 (空になったフォルダを `files` から外したうえで)
- 順 7 まで消した写しで、新しい側と `tests/architecture`、`docs`、`scripts` を回すと、7,665 件が通った。落ちた 14 件と読み込めなかった 24 件は、すべて `tests/architecture`、`docs`、`scripts` にあり、`tests/game_world`、`being`、`play_session`、`eventing`、`persistence`、`experiment` には無い。落ちたうちの 1 件 (`test_ci_workflow.py`) は、写しに `.test_durations` を入れなかったためで、消したこととは関係が無い
- 同じ写しで `tests/domain/sns`、`tests/application/social`、`tests/infrastructure/repository` を回すと、1,016 件が通り、1 件が落ち、4 ファイルが読み込めなかった。SNS の試験の一部は、順 1〜7 で消えるものを借りている

この写しでは、消すものを import している試験を、中身を見ずに全部外した。このため次のことは確かめていない:

- 各順の PR で CI 全体が緑になること。4-3 の試験の直しが要る
- 外した試験の中に、新しい世界にも要る決まりが混ざっていないこと。消すときに 1 本ずつ見る
- 順 8 から 10。SNS の道連れの数は import をたどった計算だけで、実際には切っていない
- 文書の分け方。ファイル名と古いパスの有無で分けただけで、全部は読んでいない
