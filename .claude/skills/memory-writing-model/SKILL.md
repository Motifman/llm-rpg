---
name: memory-writing-model
description: 短期記憶からエピソードといきさつを裏で書き起こす流れを TLA+ のモデルで検査する。対象は ShortTermMemory.end_turn / add_backstory、WriteEpisodesHandler、WriteBackstoryHandler、AsyncEventExecutor、LeaveEnvironment、run の中断・再開と入り直し。この流れのコードを変えたとき、またはエピソードが重なる・抜けるという疑いを確かめるときに使う。
---

# 記憶の書き起こしのモデル検査

## 何を守っているか

- **エピソードは 2 回書かれない** (`NoEpisodeWrittenTwice`)。同じ出来事が 2 つのエピソードに入ると、思い出すたびに同じ話が重なって見える。
- **出来事は、黙って消えない** (`NoSilentLoss`)。起きた出来事は、いつでも次のどれかに当てはまる。
  - エピソードに書かれた
  - 書けなかったことが失敗として数えられた (`handler_failed`、`payment_refused`、`capacity`、`shutdown_timeout`)か、不具合として error ログに残った
  - 書き起こしの途中にある
  - まだ短期記憶にあり、書いた所の印より後にある

  これが破れると、エージェントは自分の過去を失い、run の報告にも何も出ない。
- **不具合のあった run は、終わりにも続きにも進まない** (`DefectStopsTheRun`)。裏の書き起こしでこちらのコードの不具合が起きたら、止め方の印を書く前に止まる (design_decisions D2563)。破れると、記憶の欠けた run が最後まで回ったことになるか、続きから回せてしまう。

モデルは [formal/memory_writing/MemoryWriting.tla](../../../formal/memory_writing/MemoryWriting.tla) にある。検査器には TLC (TLA+ のモデル検査器) を使う。この流れが壊れるのは、裏のスレッドの書き起こし、ターン、離れること、中断と再開が混ざる順によってである。混ざり方をすべてたどれるモデル検査が、この問いに合う。

## いつ使うか

次のファイルの、下の対応表に出てくる部分を変えたら回す。sync commit のあとにこれらのファイルが変わっていれば、`check.sh` がファイル名を出して知らせる。

- `src/ai_rpg_world/being/domain/short_term_memory.py`
- `src/ai_rpg_world/being/domain/turns_written_in_episodes.py`
- `src/ai_rpg_world/being/domain/memory_turn.py`
- `src/ai_rpg_world/being/application/end_being_turn.py`
- `src/ai_rpg_world/being/application/choose_action.py` (`take_in_finished` を呼ぶ所)
- `src/ai_rpg_world/being/application/add_backstory_to_short_term_memory.py`
- `src/ai_rpg_world/being/application/episode_writing.py`
- `src/ai_rpg_world/being/application/leave_environment.py`
- `src/ai_rpg_world/being/application/write_episodes_on_leaving.py`
- `src/ai_rpg_world/being/application/handlers/write_episodes_handler.py`
- `src/ai_rpg_world/being/application/handlers/write_backstory_handler.py`
- `src/ai_rpg_world/being/infrastructure/memory_writing_on_threads.py`
- `src/ai_rpg_world/eventing/async_delivery.py`
- `src/ai_rpg_world/eventing/dispatcher.py`
- `src/ai_rpg_world/play_session/application/end_play_session.py`
- `src/ai_rpg_world/play_session/application/resume_play_session.py`
- `src/ai_rpg_world/experiment/infrastructure/game_world_play.py` (`play` で止める所)

sync commit: 78832e951d757c538c93f889b5eb6ab9cf84cf2e

モデルが上のコードを写していることは、この commit で確かめた。sync commit を新しい commit に進めてよいのは、コードを読み直して、モデルと合っていると確かめたときだけ。PR は squash でマージされ、ブランチのコミットは `main` に残らない。sync commit には、マージしたあとの `main` のコミットを書く。

## 回し方

```bash
formal/memory_writing/check.sh            # 6 つの設定。3 分ほど
formal/memory_writing/check.sh --mutants  # 加えて、わざと壊したモデル 9 つが捕まることも確かめる。3 分半ほど
```

設定は 2 系統ある。短い系統は、ターンを 8 までとし、次のターンに入る観測と入り直しを含める。長い系統は、ターンを 11 までとし、上限で外すことが何度も起きる。ただし次のターンに入る観測は含めない。

| 行 | 意味 |
|---|---|
| `OK no_duplicates.cfg` / `no_duplicates_long.cfg` `holds` | 離れるときの待ちが時間切れになる場合も含めて、エピソードは重ならない |
| `OK no_loss_when_leave_waits.cfg` / `..._long.cfg` `holds` | 離れるときの待ちが時間切れにならなければ、出来事は黙って消えない |
| `OK no_loss.cfg holds` | 離れるときの待ちが時間切れになっても、出来事は黙って消えない |
| `OK stops_on_defect.cfg holds` | 不具合がいつ起きても、終わりにも続きにも進まない |
| `FAIL ...` | 期待と違う。反例は `formal/memory_writing/out/<設定>.log` にある |
| `covered code changed since sync commit ...` | 対象のコードが変わった。モデルがまだ合っているかを確かめる |

TLC の結果は `/statechart` で読む。違反の反例も、通ったときの状態のつながりも扱える。違反は、最短の経路としてふつうの言葉で出る。

## 直したこと

### F1: 離れるときの待ちの間にいきさつだけが反映されると、その範囲のエピソードが黙って消えていた

Issue: https://github.com/Motifman/llm-rpg/issues/2417 / design_decisions D2417

前は、短期記憶が「エピソードに書いた所の最後のターン」(印) だけを持っていた。範囲のいきさつが先に反映されて出来事が外れると、離れるときの書き起こしはその範囲を書かずに、印を最後のターンまで進めた。そのあと遅れて届いたエピソードは、印より前の範囲として `already_written` で捨てられた。上限 (`FORCED_FOLD_TURNS`) で外れた範囲でも、同じことが起きた。

今は、短期記憶が書いたターンの範囲 (`TurnsWrittenInEpisodes`) を持つ。`AddEpisodesToMemory.add` は、遅れた結果の範囲が書いた範囲と重なるときだけ捨てる。回帰テストは `tests/being/application/test_leave_environment.py` の `TestEpisodesFinishedAfterLeaving` にある。

直したあとは、裏の結果が Being ごとの届いた順でなく、どの順で反映されても、2 つの性質は破れない。「届いた順を守らない」変異はどの設定でも落ちなくなったので、変異の一覧から外した。

## モデルとコードの対応

| モデル | コード |
|---|---|
| `EndTurn` (`TakeTurn` / `TurnWithoutMove`) | `ShortTermMemory.end_turn`。`EndBeingTurn` から 1 ターンに 1 回呼ばれる。手が無くても呼ばれ、そのときターンは進まない |
| `FOLD` / `RECENT` / `OVERDUE` / `FORCED` | `FOLD_TURNS` / `RECENT_TURNS` / `BACKSTORY_OVERDUE_TURNS` / `FORCED_FOLD_TURNS`。比 (2 倍、同じ、`RECENT + 2 * FOLD`) を保ったまま小さくした |
| `mem` の要素 `<<ターン, 種類>>` | `_experiences`。自分の行動はそのターン、他人の出来事の観測は次のターンに入る (`perceive` の `current + 1`) |
| `PerceiveNext` | 他人の出来事の `perceive`。ターンを終える前に、次のターンの番号で入る |
| `recentFrom` | `_recent_from` |
| `awaitedUntil`、`awaitedSince` | `_awaited` (`AwaitedBackstory`) |
| `writtenUntil` | `written_in_episodes_until` (書いた範囲の最後のターン)。`unsummarized()` の区切りと `separate_on_leaving` が使う |
| `latestBackstory` | `_backstories[-1].until_turn` |
| `Submit` の 2 つの仕事の順 (いきさつ → エピソード) | `MemoryWritingOnThreads.write_with` で登録する順と、`EventDispatcher` が登録順に投入すること。どちらの仕事も、受け手のキーは `being_id` |
| `Submit` の上限 (`MaxPending`) | `AsyncEventExecutor._accept` の `pending_count >= max_pending`。`capacity` で断ったエピソードは失敗として数えられる |
| `pending`、`ready` (先頭から 1 つずつ) | `AsyncEventExecutor._queues[key]`、`_ready[key]`。Being ごとに届いた順 |
| `RunJob` / `FailJob` | `_run_recipient` の `work.run()` の成功と、LLM から使える返事を得られなかった失敗 (`handler_failed` と数える。支払いで断られたとき (HTTP 402) は `payment_refused` と数える) |
| `BreakJob` / `BreakOnApply` | `work.run()` と `handler.apply` の不具合。`MemoryWritingOnThreads._note_defect` が覚え、error ログに残す。モデルでは、ログに残ったことも `counted` に入れる |
| `defect` | `MemoryWritingOnThreads._first_defect` |
| `StopOnDefect` → `"broken"` | `_raise_defect` が `take_in_finished`・`finish`・`shutdown` で投げ、`GameWorldPlay.play` が書き終わった分を記憶に入れてから抜けること。モデルは不具合のあともしばらく進めてよい (起きうる順はモデルのほうが多い) |
| `Resume` と `Finish` の `~defect` | `play` が、止め方の印 (`stop`) の前に `memory_writing.shutdown()` を呼び、不具合があればそこで抜けること |
| `carriedOn` | モデルだけの記録。不具合を持ったまま `Resume` か `Finish` に進んだか |
| `ApplyResult` (play の間はいつでも) | `ChooseAction.prompt` の先頭の `take_in_finished`。コードではターンの始めだけで反映するが、モデルはいつでも反映できる (起きうる順はモデルのほうが多い) |
| `ApplyBackstory` | `AddBackstoryToShortTermMemory` → `ShortTermMemory.add_backstory`。古い範囲は `ShortTermMemoryStaleBackstoryException` で断る |
| `ApplyEpisodes` | `AddEpisodesToMemory.add`。`has_written_in_episodes` が、結果の範囲 (`ShortTermMemoryRangeFilledEvent.span_to_write_in_episodes`) が書いた範囲と重なるかを見て、重ならなければ入れて `mark_written_in_episodes` で範囲を足す |
| `writtenSpans` | `ShortTermMemory._written_in_episodes` (`TurnsWrittenInEpisodes`)。モデルではターンの集まりで持つ |
| `Job(...).from`、`Span(j.from, j.until)` | `span_to_write_in_episodes`: 範囲の始まり (`range_from`) と書いた所の次のターンの遅いほうから、範囲の終わりまで |
| エピソードの材料 (`eps.material`) | `ShortTermMemoryRangeFilledEvent.experiences_to_write_in_episodes` |
| `StartLeaving` → `ApplyResult` → `WriteOnLeaving` / `FailOnLeaving` | `EndPlaySession` が Being ごとに呼ぶ `LeaveEnvironment.execute`。`finish` で待ち、終わった分を反映する。そのあと `WriteEpisodesOnLeaving.execute` が `unsummarized()` を書き、印を最後のターンへ進める。離れるときに書いた範囲は、材料を読んだときの `span_of_unsummarized()`。外れた範囲は含めない。コードは読むことと書いたとすることを別の確定の範囲で行うが、書いたとする範囲は読んだときに決めるので、モデルでは 1 手にまとめた。書き手が使える返事を得られなければ、理由を返して離れ終え、範囲は増えない |
| `LeaveWaitMayRunOut` | `finish` の `wait_for` が `writing_wait_limit_seconds` で切れるか |
| `Interrupt` → `Resume` | `GameWorldPlay.play` が `INTERRUPTED` で止めるとき (支払いの断りで巡りの途中で止めるときも同じ) に呼ぶ `memory_writing.shutdown()` と、続きから回す run。新しい run では、仕事の列は空から始まり、短期記憶はそのまま続く |
| `ShutDown` → `Finish` | run の終わりの `memory_writing.shutdown()`。`AsyncEventExecutor.shutdown` が残った仕事を `shutdown_timeout` として捨て、`apply_all_results` が終わった分を反映する |
| `Reenter` | 終わり (`ENDED`) で止め、世界がまだ続いている run を続きから回すとき、`ResumePlaySession` が `EnterEnvironment` で入り直させる。短期記憶はそのまま続く。ターンは、離れたときの `MemoryTurn.separate_on_leaving` で、書いた所が今のターンより先なら 1 進んでいる |
| `MaxRestarts` | `Resume` と `Reenter` を合わせた回数 |
| `occurred` | モデルだけの記録。起きた出来事の集まりで、`NoSilentLoss` が見る |

### 省いたもの

- **Being は 1 人だけにした。** Being ごとの列は互いに独立である。混ざるのは `capacity` の数え方だけで、それは `MaxPending` を小さくすれば 1 人でも起こせる。
- **出来事の中身、並び順 (`_in_recent_order`)、返事を待っている 1 手 (`_awaiting`) は省いた。** どれも、どのターンまでを外すか、どこまで書いたかには関わらない。
- **いきさつの世代の上限 (`BACKSTORY_GENERATIONS`) は省いた。**
- **材料を組む所 (`prepare_failed`) と仕事を渡す所 (`submit_failed`) の不具合は、別の手にしていない。** 仕事を受けた直後に `BreakJob` が起きるのと同じ形になる。
- **不具合で止まったあとの記憶は、調べない。** 続きから回せないので、次の run には渡らない。

## 範囲

- **短い系統**: `FOLD = 2` (範囲は 4 ターン、上限は 8 ターン)、ターンは 8 まで、仕事の列の上限は 3、中断・再開と入り直しは合わせて 1 回まで。この範囲をすべてたどる。
- **長い系統**: 同じ上限で、ターンは 11 まで。次のターンに入る観測は含めない。

これより長い run や大きな上限での振る舞いは保証しない。決まりは、範囲の大きさの比だけで決まる。範囲が埋まる・遅れる・上限で外す・中断して再開する・入り直す、はどれもこの範囲の中で起きる。それぞれの手が働いていることは、`--mutants` の 9 つの変異がそれぞれの性質を落とすことで確かめた。

## 本当の不具合か、モデルの誤りか

`FAIL` が出たら、反例を `/statechart` で読み、上の対応表を使って 1 手ずつコードに戻す。

- **モデルの誤り**: 反例のある 1 手に当たるコードが無い場合、またはコードではまとめて起きる 2 つの手がモデルでは分かれている場合。モデルを直す。
- **本当の不具合**: どの 1 手もコードで起こせる場合。モデルや性質を弱めて通さない。F1 のときのように、本物のクラスを順に呼ぶ短い再現を作って確かめ、報告する。

モデルを書き換えたら、必ず `--mutants` まで回す。ある手で、変えた変数を `UNCHANGED` にも書いてしまうと、その手は一度も起きなくなる。検査は通るが、何も確かめていない。この形の誤りは `--mutants` でしか見つからない (このモデルを作るときに一度起きた)。

## 意図してコードを変えたとき

1. 変えた関数に当たるモデルの部分を、対応表で探して直す。新しい手や状態が増えたら、対応表に行を足す。
2. `check.sh --mutants` を回す。`STALE` が出たら、その変異をモデルの新しい文に合わせて直す。変異はどれも、1 つの性質を落とすことを確かめるためにある。
3. 通ったら、モデルがコードを写していることを読み直して確かめ、`sync commit:` を今の commit に進める。

## Setup

TLC は v1.7.4 (`TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802)`) を使う。Java 11 以上が要る。

```bash
mkdir -p ~/.local/opt/tla ~/.local/bin
curl -fsSL -o ~/.local/opt/tla/tla2tools.jar https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
echo "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88  $HOME/.local/opt/tla/tla2tools.jar" | sha256sum -c
printf '#!/usr/bin/env bash\nexec java -XX:+UseParallelGC -cp "$HOME/.local/opt/tla/tla2tools.jar" tlc2.TLC "$@"\n' > ~/.local/bin/tlc
chmod +x ~/.local/bin/tlc
```
