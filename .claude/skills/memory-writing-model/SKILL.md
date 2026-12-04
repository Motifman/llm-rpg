---
name: memory-writing-model
description: 短期記憶からエピソードといきさつを裏で書き起こす流れを TLA+ のモデルで検査する。対象は ShortTermMemory.end_turn / add_backstory、WriteEpisodesHandler、WriteBackstoryHandler、AsyncEventExecutor、LeaveEnvironment、run の中断・再開と入り直し。この流れのコードを変えたとき、またはエピソードが重なる・抜けるという疑いを確かめるときに使う。
---

# 記憶の書き起こしのモデル検査

## 何を守っているか

- **エピソードは 2 回書かれない** (`NoEpisodeWrittenTwice`)。同じ出来事が 2 つのエピソードに入ると、思い出すたびに同じ話が重なって見える。
- **出来事は、黙って消えない** (`NoSilentLoss`)。起きた出来事は、いつでも次のどれかに当てはまる。
  - エピソードに書かれた
  - 書けなかったことが失敗として数えられた (`handler_failed`、`capacity`、`shutdown_timeout`)
  - 書き起こしの途中にある
  - まだ短期記憶にあり、書いた所の印より後にある

  これが破れると、エージェントは自分の過去を失い、run の報告にも何も出ない。

モデルは [formal/memory_writing/MemoryWriting.tla](../../../formal/memory_writing/MemoryWriting.tla) にある。検査器には TLC (TLA+ のモデル検査器) を使う。この流れが壊れるのは、裏のスレッドの書き起こし、ターン、離れること、中断と再開が混ざる順によってである。混ざり方をすべてたどれるモデル検査が、この問いに合う。

## いつ使うか

次のファイルの、下の対応表に出てくる部分を変えたら回す。sync commit のあとにこれらのファイルが変わっていれば、`check.sh` がファイル名を出して知らせる。

- `src/ai_rpg_world/being/domain/short_term_memory.py`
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

sync commit: 4c7f97bf254e4c8b63481f2216c715b904d4aa45

モデルが上のコードを写していることは、この commit で確かめた。sync commit を新しい commit に進めてよいのは、コードを読み直して、モデルと合っていると確かめたときだけ。

## 回し方

```bash
formal/memory_writing/check.sh            # 5 つの設定。1 分弱
formal/memory_writing/check.sh --mutants  # 加えて、わざと壊したモデル 5 つが捕まることも確かめる。1 分ほど
```

設定は 2 系統ある。短い系統は、ターンを 8 までとし、次のターンに入る観測と入り直しを含める。長い系統は、ターンを 11 までとし、上限で外すことが何度も起きる。ただし次のターンに入る観測は含めない。

| 行 | 意味 |
|---|---|
| `OK no_duplicates.cfg` / `no_duplicates_long.cfg` `holds` | 離れるときの待ちが時間切れになる場合も含めて、エピソードは重ならない |
| `OK no_loss_when_leave_waits.cfg` / `..._long.cfg` `holds` | 離れるときの待ちが時間切れにならなければ、出来事は黙って消えない |
| `OK no_loss.cfg violated` | 時間切れの場合は、下の F1 で消える。F1 が直るまでは、violated が期待どおりの結果 |
| `FAIL ...` | 期待と違う。反例は `formal/memory_writing/out/<設定>.log` にある |
| `covered code changed since sync commit ...` | 対象のコードが変わった。モデルがまだ合っているかを確かめる |

TLC の結果は `/statechart` で読む。違反の反例も、通ったときの状態のつながりも扱える。違反は、最短の経路としてふつうの言葉で出る。

## 見つかっていること

### F1: 離れるときの待ちの間にいきさつだけが反映されると、その範囲のエピソードが黙って消える

Issue: https://github.com/Motifman/llm-rpg/issues/2417

`no_loss.cfg` の反例は、次の順で起きる。

1. ターンが進み、範囲が埋まる。`ShortTermMemory.end_turn` が `ShortTermMemoryRangeFilledEvent` をためる。同じ Being の列に、いきさつの書き起こしとエピソードの書き起こしが、この順で入る。
2. いきさつだけが先に書き終わる。エピソードはまだ書いている途中である。
3. いきさつが反映される。反映されるのは、次のターンの始めの `ChooseAction.prompt` (`take_in_finished`) か、離れるときの `MemoryWritingOnThreads.finish` (`apply_results`) である。`add_backstory` は、範囲の出来事を短期記憶から外す。
4. 離れるときに `finish` は、エピソードの書き起こしを `writing_wait_limit_seconds` まで待つ。それでも終わらないと、`wait_limit_passed` が数えられる。
5. `WriteEpisodesOnLeaving` は、残った出来事 (`unsummarized()`) だけを書き、書いた所の印を最後のターンまで進める。手順 3 で外された範囲は、ここに入らない。
6. 遅れたエピソードが、run の終わりの `shutdown` の待ち (もう一度 `writing_wait_limit_seconds`) の中で書き終わる。すると `apply_all_results` が反映を試みる。しかし `AddEpisodesToMemory.add` は、この範囲を「もう書いた範囲」(`already_written`) とみなして捨てる。失敗としては数えられない。

その範囲の出来事は、エピソードにも短期記憶にも残らない。run の報告では、`late_ranges_dropped` (書き終える前に離れ、同じ範囲を書いていたので捨てた) に数えられるだけである。手順 6 の待ちも過ぎた場合は、`shutdown_timeout` として失敗に数えられる。そのため、黙って消えるのは手順 6 の待ちの中で書き終わったときに限られる。

`unsummarized()` のドックストリングは「裏の書き起こしが終わらないまま離れても、その範囲が抜け落ちないように」と約束している。いきさつが先に反映されると、この約束は守られない。

本物のクラスでも同じことが起きる。

```bash
PYTHONPATH=. uv run python formal/memory_writing/reproduce_f1.py
```

このスクリプトは、`ShortTermMemory` に 20 ターン分の出来事を入れて範囲を埋める。続いて、`finish` の中でいきさつだけを反映してから、`LeaveEnvironment` を実行する。離れるときに書かれるのは「出来事10〜20」だけである。遅れて届いた「出来事1〜9」は `already_written=True` で捨てられ、`lost:` に並ぶ。終了コードは、消えた出来事があれば 1、F1 が直れば 0 になる。

このスクリプトは、本物の `AsyncEventExecutor` を通していない。「いきさつは `_ready` にあり、エピソードはまだ実行中」という状態に届くことは、`async_delivery.py` の `_run_recipient` と `wait_for` を読んで確かめた。

モデルの上でも確かめた。`ApplyEpisodes` の判定を、書いた所の印ではなく、範囲の出来事が実際にエピソードにあるかで行う版に変えると、`no_loss.cfg` も含めて違反は出なかった。今の範囲で消える経路は、この 1 つだけである。

起きる条件は、離れるときに、ある範囲のエピソードがまだ書いている途中で、同じ範囲のいきさつは書き終わっていること。範囲は Being ごとに 10 ターンに 1 回埋まる。実 LLM の profile では、`writing_wait_limit_seconds` は 60 秒である。

F1 を直したら、`check.sh` の `no_loss.cfg` の期待を `holds` に変え、この節を消す。

## モデルとコードの対応

| モデル | コード |
|---|---|
| `EndTurn` (`TakeTurn` / `TurnWithoutMove`) | `ShortTermMemory.end_turn`。`EndBeingTurn` から 1 ターンに 1 回呼ばれる。手が無くても呼ばれ、そのときターンは進まない |
| `FOLD` / `RECENT` / `OVERDUE` / `FORCED` | `FOLD_TURNS` / `RECENT_TURNS` / `BACKSTORY_OVERDUE_TURNS` / `FORCED_FOLD_TURNS`。比 (2 倍、同じ、`RECENT + 2 * FOLD`) を保ったまま小さくした |
| `mem` の要素 `<<ターン, 種類>>` | `_experiences`。自分の行動はそのターン、他人の出来事の観測は次のターンに入る (`perceive` の `current + 1`) |
| `PerceiveNext` | 他人の出来事の `perceive`。ターンを終える前に、次のターンの番号で入る |
| `recentFrom` | `_recent_from` |
| `awaitedUntil`、`awaitedSince` | `_awaited` (`AwaitedBackstory`) |
| `writtenUntil` | `_written_in_episodes_until` (`mark_written_in_episodes`) |
| `latestBackstory` | `_backstories[-1].until_turn` |
| `Submit` の 2 つの仕事の順 (いきさつ → エピソード) | `MemoryWritingOnThreads.write_with` で登録する順と、`EventDispatcher` が登録順に投入すること。どちらの仕事も、受け手のキーは `being_id` |
| `Submit` の上限 (`MaxPending`) | `AsyncEventExecutor._accept` の `pending_count >= max_pending`。`capacity` で断ったエピソードは失敗として数えられる |
| `pending`、`ready` (先頭から 1 つずつ) | `AsyncEventExecutor._queues[key]`、`_ready[key]`。Being ごとに届いた順 |
| `RunJob` / `FailJob` | `_run_recipient` の `work.run()` の成功と失敗 (`handler_failed`) |
| `ApplyResult` (play の間はいつでも) | `ChooseAction.prompt` の先頭の `take_in_finished`。コードではターンの始めだけで反映するが、モデルはいつでも反映できる (起きうる順はモデルのほうが多い) |
| `ApplyBackstory` | `AddBackstoryToShortTermMemory` → `ShortTermMemory.add_backstory`。古い範囲は `ShortTermMemoryStaleBackstoryException` で断る |
| `ApplyEpisodes` | `AddEpisodesToMemory.add` の `has_written_in_episodes` の判定と `mark_written_in_episodes` |
| エピソードの材料 (`eps.material`) | `ShortTermMemoryRangeFilledEvent.experiences_to_write_in_episodes` |
| `StartLeaving` → `ApplyResult` → `WriteOnLeaving` / `FailOnLeaving` | `EndPlaySession` が Being ごとに呼ぶ `LeaveEnvironment.execute`。`finish` で待ち、終わった分を反映する。そのあと `WriteEpisodesOnLeaving.execute` が `unsummarized()` を書き、印を最後のターンへ進める。書けなければ例外で抜け、印は進まない |
| `LeaveWaitMayRunOut` | `finish` の `wait_for` が `writing_wait_limit_seconds` で切れるか |
| `Interrupt` → `Resume` | `GameWorldPlay.play` が `INTERRUPTED` で止めるときに呼ぶ `memory_writing.shutdown()` と、続きから回す run。新しい run では、仕事の列は空から始まり、短期記憶はそのまま続く |
| `ShutDown` → `Finish` | run の終わりの `memory_writing.shutdown()`。`AsyncEventExecutor.shutdown` が残った仕事を `shutdown_timeout` として捨て、`apply_all_results` が終わった分を反映する |
| `Reenter` | 結末 (`ENDED`) で止めた run を続きから回すとき、`ResumePlaySession` が `EnterEnvironment` で入り直させる。短期記憶はそのまま続く。ターンは、離れたときの `MemoryTurn.separate_on_leaving` で、書いた所が今のターンより先なら 1 進んでいる |
| `MaxRestarts` | `Resume` と `Reenter` を合わせた回数 |
| `occurred` | モデルだけの記録。起きた出来事の集まりで、`NoSilentLoss` が見る |

### 省いたもの

- **Being は 1 人だけにした。** Being ごとの列は互いに独立である。混ざるのは `capacity` の数え方だけで、それは `MaxPending` を小さくすれば 1 人でも起こせる。
- **出来事の中身、並び順 (`_in_recent_order`)、返事を待っている 1 手 (`_awaiting`) は省いた。** どれも、どのターンまでを外すか、どこまで書いたかには関わらない。
- **いきさつの世代の上限 (`BACKSTORY_GENERATIONS`) は省いた。**
- **`prepare_failed`、`submit_failed`、反映の失敗 (`application_failed`) は、モデルにない。** どれも失敗として数えられる。ただし数えられるだけで、出来事が残るとは限らない。たとえば、いきさつが先に反映されて範囲が外れたあと、エピソードの反映が落ちると、出来事は短期記憶にも残らない。

## 範囲

- **短い系統**: `FOLD = 2` (範囲は 4 ターン、上限は 8 ターン)、ターンは 8 まで、仕事の列の上限は 3、中断・再開と入り直しは合わせて 1 回まで。この範囲をすべてたどる。
- **長い系統**: 同じ上限で、ターンは 11 まで。次のターンに入る観測は含めない。

これより長い run や大きな上限での振る舞いは保証しない。決まりは、範囲の大きさの比だけで決まる。範囲が埋まる・遅れる・上限で外す・中断して再開する・入り直す、はどれもこの範囲の中で起きる。それぞれの手が働いていることは、`--mutants` の 5 つの変異がそれぞれの性質を落とすことで確かめた。

## 本当の不具合か、モデルの誤りか

`FAIL` が出たら、反例を `/statechart` で読み、上の対応表を使って 1 手ずつコードに戻す。

- **モデルの誤り**: 反例のある 1 手に当たるコードが無い場合、またはコードではまとめて起きる 2 つの手がモデルでは分かれている場合。モデルを直す。
- **本当の不具合**: どの 1 手もコードで起こせる場合。モデルや性質を弱めて通さない。F1 のように、本物のクラスを順に呼ぶ短い再現を作って確かめ、報告する。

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
