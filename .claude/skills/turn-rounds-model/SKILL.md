---
name: turn-rounds-model
description: ターンの巡り (TurnRounds、BeingsTakingTurnsAtOnce / OneByOne、PlayRounds) を TLA+ のモデルで検査する。並べて考えた手が考え終わった順に確定するときの、観測の預かりと受け渡し、待つ人の起こし方、行為の途中の人への呼びかけ、巡りの途中で止まること、を全部の順でたどる。この流れのコードを変えたとき、または手番や観測が抜ける・重なるという疑いを確かめるときに使う。
---

# ターンの巡りのモデル検査

## 何を守っているか

- **観測は 2 回渡されない** (`NoObservationPassedTwice`)。同じ出来事が、本人の記憶に 2 回入らない。
- **起きた観測は、渡されているか、預かられているかのどちらか** (`EveryObservationIsPassedOrHeld`)。途中で捨てられない。
- **止まったときに、預かったままの観測が無い** (`NothingHeldWhenStopped`)。巡りの途中で止まっても、残りの人に考えるのをやめさせて渡す。
- **巡りの切れ目では、預かっている観測が無い** (`NothingHeldBetweenRounds`)。`TurnRounds.open_round` は預かりを空にしてから巡りを始め、「ここで捨てるものは無い」と注記している。それが本当に成り立つかを見る。
- **待っている人は、`wake_waiting_after` の巡り数を超えて飛ばされない** (`WaitingIsBounded`)。手が空いている人が、いつまでも待たされない。
- **行為の途中の人への呼びかけは、次の巡りの手番になる** (`CallGivesTheNextTurn`)。呼びかけが本人の場面を組んだあとに届いた場合 (預かられた場合も含む) と、手番の無い巡りに届いた場合が対象。次の巡りで行為の途中なら、手番が回る。
- **目立つ出来事に気づいた人は、手が空いていれば、次の巡りの手番になる** (`WakingGivesTheNextTurn`)。待つと決めた人も起きる。対象になる観測の届き方は、呼びかけと同じ。自分の行為で自分に届いたものは除く。
- **待つと決めた人の休みは、理由なく切り上げられない** (`RestEndsOnlyForAReason`)。待つと決めてから `wake_waiting_after` の巡り数だけ手番が飛ぶか、目立つ出来事に気づくまで、手が空いていても手番は回らない。待っているあいだに行為の途中で呼ばれて手番を取ったら、そのあとは見ない。
- **手が空いている人が飛ばされるのは、待つと決めたか、選べなかったあとだけ** (`FreePeopleAreSkippedOnlyForAReason`)。待つ理由の無い人が手を打ったあとは、次も手が空いていれば手番になる。待っているあいだに、目立つ出来事ではない呼びかけで行為の途中に手番が回り、手を打っても、待ちは残る。
- **考えている最中の人には、どの観測も渡らない** (`NothingIsPassedWhileChoosing`)。呼びかけでも目立つ出来事でもない、ふつうの観測も預かる。
- **世界が終わったあとに、巡りは続かない** (`NoRoundAfterTheWorldEnds`)。
- **巡りの頭で動けない人には、その巡りの手番が回らない** (`UnablePeopleGetNoTurn`)。巡りの途中で倒れた人には手番が残り、その人の行為は世界の側が断る。
- **行為の途中の人に手番が回るのは、呼ばれたときだけ** (`MiddleTurnOnlyWhenCalled`)。手番の無い巡り (気を失っていた、移動していた) に届いた呼びかけは、その次の巡りまでで消える。いつまでも持ち越されない。
- **巡りの途中で、考えている人を手放して止まるのは、世界が終わったときだけ** (`OnlyTheWorldEndingStopsMidRound`)。選べない失敗が続いたときは、その巡りを閉じてから止まる。
- **1 つの巡りの中の失敗だけでは諦めない** (`NobodyGivesUpWithinOneRound`)。同じ巡りで誰かが選べたあとや、諦めた run を続けた最初の巡りで、諦めることは無い。
- **続きから回した run は、巡りを 1 つも回さずに止まることが無い** (`ResumedPlayDoesNotStopAtOnce`)。支払いの断りで開いたまま止めた巡りを続けるときは見ない。続けてもまた断られれば、すぐ止まるのが決まり (D2761)。
- **諦めた run を続けたら、自分で待つと決めたことの無い人は、手が空いていれば最初の巡りで手番になる** (`EveryoneWhoOnlyFailedActsAfterResuming`)。失敗で入った待ちを残さない。
- **世界が終わった run は続けられない** (`EndedWorldIsNotResumed`)。
- **巡りを開いたまま止まるのは、世界が終わったときか、支払いを理由に断られた人の手番が残っているときだけ** (`RoundLeftOpenOnlyForAReason`)。
- **手番の残った巡りを閉じない** (`NoTimePassesWithTurnsLeft`)。支払いを理由に断られた人の手番が残るあいだは、時間が進まない。
- **断られた人の手番は、巡りに残り、考えている人とは重ならない** (`TypeOK` の `refused`)。続きでは、その人たちだけが考え、先に手を打った人は、その巡りで 2 回目の手番をもらわない (`TypeOK` の `choosing \subseteq due \ finished`)。
- **止まらなくなる状態が無い。** TLC の deadlock 検査で見る。巡りが閉じられない、誰も手を打てない、といった状態のこと。

並べて考える (`BeingsTakingTurnsAtOnce`) と、手は考え終わった順に確定する。その順によって、誰の観測を預かるか、誰が待つか、いつ止まるかが変わる。順の組み合わせをすべてたどるため、TLC (TLA+ のモデル検査器) を使う。

モデルは [formal/turn_rounds/TurnRounds.tla](../../../formal/turn_rounds/TurnRounds.tla) にある。呼びかけの 2 つの性質と、起こすことの性質は、コードの `addressed` と `waiting` の更新を写さずに書いた。「呼ばれたか」(`calledPending`)、「目立つ出来事があったか」(`wokenPending`) という、モデルだけの記録から決めている。場面は巡りの頭で全員ぶん組み終えるので、ほかの人の手で起きた観測は、いつも本人の場面のあとに届いたものとして数える。休みの性質も、`waiting` が覚えている巡りの番号を見ずに、残りの休みの数 (`restLeft`) を数え下ろして決めている。`calledPending` と `wokenPending` は観測が起きたときに付け、預かりや受け渡しの結果は見ない。

## いつ使うか

次のファイルの、下の対応表に出てくる部分を変えたら回す。sync commit のあとにこれらのファイルが変わっていれば、`check.sh` がファイル名を出して知らせる。

- `src/ai_rpg_world/play_session/domain/turn_rounds.py`
- `src/ai_rpg_world/play_session/domain/waiting_people.py`
- `src/ai_rpg_world/play_session/domain/observations_held_while_choosing.py`
- `src/ai_rpg_world/play_session/domain/choice_failure_streak.py`
- `src/ai_rpg_world/play_session/domain/failures_by_person.py`
- `src/ai_rpg_world/play_session/domain/open_round.py`
- `src/ai_rpg_world/play_session/domain/addressed_people.py`
- `src/ai_rpg_world/play_session/application/beings_taking_turns.py`
- `src/ai_rpg_world/play_session/application/play_rounds.py`
- `src/ai_rpg_world/play_session/application/hand_observation_to_being.py`
- `src/ai_rpg_world/play_session/application/end_play_session.py`
- `src/ai_rpg_world/play_session/application/resume_play_session.py`
- `src/ai_rpg_world/play_session/infrastructure/persistence/turn_rounds_codec.py` (巡りの状態は、範囲ごとにここを通って読み書きされる)
- `src/ai_rpg_world/game_world/application/accept_world_time_passage.py`
- `src/ai_rpg_world/experiment/infrastructure/game_world_play.py` (`_stopped_as` と、止めたあとの流れ)

sync commit: 78832e951d757c538c93f889b5eb6ab9cf84cf2e

モデルが上のコードを写していることは、この commit で確かめた。sync commit を新しい commit に進めてよいのは、コードを読み直して、モデルと合っていると確かめたときだけ。PR は squash でマージされ、ブランチのコミットは `main` に残らない。sync commit には、マージしたあとの `main` のコミットを書く。

## 回し方

```bash
formal/turn_rounds/check.sh            # 7 つの設定。1 分半ほど
formal/turn_rounds/check.sh --mutants  # 加えて、わざと壊したモデル 39 個が捕まることも確かめる。2 分半ほど
```

同時に 2 つ回さない。ログと TLC の作業用の置き場所 (`out/`) を共有しているので、正しいモデルでも `FAIL ... got error` になることがある。

| 行 | 意味 |
|---|---|
| `OK at_once.cfg twelve-safety-properties holds` | 並べて考えるとき、上の性質のうち `NothingHeldWhenStopped` と、その下の 5 つと、支払いの断りの 3 つを除く 12 個が成り立ち、止まらなくなる状態も無い |
| `OK at_once_three_people.cfg twelve-safety-properties holds` | 3 人で並べて考えるときも同じ。1 人に観測が 2 つ預かられる状態は、この設定で見る |
| `OK one_by_one.cfg twelve-safety-properties holds` | 1 人ずつ考えるときも同じ。並べて考えるときの順のうち、手番の並びのとおりに考え終わるものだけをたどる |
| `OK one_by_one_longer_rest.cfg twelve-safety-properties holds` | 待つ人を起こす巡り数が 2 のときも同じ。1 のままでは、巡り数の設定を見ずに起こす誤りが見えない |
| `OK held_when_stopped.cfg NothingHeldWhenStopped holds` | 巡りの途中で止まっても、預かった観測は残らない (F1 の直し)。支払いの断りで止まるときも見る |
| `OK resuming_at_once.cfg twenty-safety-properties holds` | 並べて考え、一度だけ続きから回すとき、上の性質がすべて成り立つ。諦めて止めた run、巡りの上限で止めた run、支払いの断りで巡りを開いたまま止めた run を続ける |
| `OK resuming_one_by_one.cfg twenty-safety-properties holds` | 1 人ずつ考えるときも同じ |
| `FAIL ... got deadlock` | 止まらなくなる状態がある。反例は `formal/turn_rounds/out/<設定>.log` |
| `FAIL ...` | 期待と違う。反例は `formal/turn_rounds/out/<設定>.log` |
| `covered code changed since sync commit ...` | 対象のコードが変わった。モデルがまだ合っているかを確かめる |

TLC の結果は pstack の `/statechart` で読む。無ければログをそのまま読む。違反の反例も、通ったときの状態のつながりも扱える。違反は、最短の経路としてふつうの言葉で出る。

## 見つかっていること

### F1: 巡りの途中で止まると、まだ考えていた人に預けた観測が渡されなかった (直した)

Issue: https://github.com/Motifman/llm-rpg/issues/2432 。決まりと理由は [D2432](../../../docs/design_decisions/D2432.md)。

新しい世界の実際の run は、すべて並べて考える (`GameWorldPlay` の `turns_at_once` の既定は `True`)。誰かの手で世界が終わると、`PlayRounds` は巡りの途中で止まり、まだ考えていた人の `finish_turn` は呼ばれない。預かりを渡す所が `finish_turn` だけだったので、その人たちは最後に起きたことを知らずに環境を離れていた。

いまは、`EndPlaySession` が環境を離れさせる前に `TurnRounds.let_everyone_stop_choosing` を呼び、預かりを渡す。モデルでは `LetEveryoneStopChoosing` に当たる。この手を外した変異では、`NothingHeldWhenStopped` が破れる。

本物の run の配線では、`tests/experiment/infrastructure/test_people_still_choosing_remember_how_the_world_ended.py` が見る。短期記憶とエピソードに入ることは、モデルには無い。

次の場合には、渡す預かりが無い。

- **選べない失敗が続いて止まったとき。** 巡りを閉じてから止まるので、全員がターンを終えて、預かりを受け取っている (F2)。
- **時間を進めたあとに世界が終わったとき。** 考えている人がいないので、観測はそのまま渡る。

巡りの途中で例外が上がった場合は、渡さないと決めた (D2432)。`PlayRounds` が `let_go` してから例外を上げ直し、`EndPlaySession` も `stop` も呼ばれないので、預かりは渡されない。この経路はモデルに無い。止め方が残らないので、続きから回すのは `ResumeRefusedError` で断られる。

### F2: 巡りの途中で止めた run は、続きから回せなかった (直した)

Issue: https://github.com/Motifman/llm-rpg/issues/2433 。決まりと理由は [D2433](../../../docs/design_decisions/D2433.md)。

選べない失敗が続くと、巡りを開いたまま `ENDED` で止めていた。続きから回すと `TurnRounds.resume` が `RoundLeftOpenException` で落ち、巡りが閉じていても `given_up_on` が消えないので、すぐまた止まった。

いまは、世界が続いているかどうかで分ける。

- **選べない失敗が続いたとき**: `PlayRounds` は巡りの途中では止まらず、残りの人の選択を待って巡りを閉じる。止めるかは、次の巡りの前に問う。`INTERRUPTED` で止め、誰も環境を離れない。続けるときに、`TurnRounds.resume` が失敗の数えと、失敗で入った待ちを消す。
- **世界が終わったとき**: 手のあとなら巡りの途中で、時間を進めたあとなら巡りを閉じて、`ENDED` で止まる。失敗の連続と重なれば、世界の終わりが先。続きから回そうとすると、`_resumable_from` が断る。
- **巡りが開いたままの古い保存**: `_resumable_from` が、どの巡りが開いたままかを出して断る。モデルには無い。

本物の run の配線では、`tests/experiment/infrastructure/test_play_resumes_after_choosing_kept_failing.py` が見る。

### F3: 支払いを理由に断られても、手番を失い、世界が進んだ (直した)

Issue: https://github.com/Motifman/llm-rpg/issues/2761 。決まりと理由は [D2761](../../../docs/design_decisions/D2761.md)。

402 の断りは一時的な失敗と同じく、選べなかった手番として数えられ、巡りを閉じて時間が進んでいた。いまは、断られた人の手番を巡りに残し (`TurnRounds.leave_turn_due`)、ほかの人の手を待ってから、巡りを開いたまま中断する。続きは `TurnRounds.take_up_round` が、開いている巡りの残りの手番から回す。モデルでは `RefuseTurn`、`StopForRefusal`、`Resume` の `refused # {}` の枝に当たる。`MayRefuse` が `TRUE` の設定 (`held_when_stopped.cfg` と `resuming_*.cfg`) でだけ起きる。

本物の run の配線では、`tests/experiment/infrastructure/test_play_resumes_after_payment_refusal.py` が見る。

## モデルとコードの対応

| モデル | コード |
|---|---|
| `phase = "between"` → `StopBetweenRounds` / `OpenRound` | `PlayRounds.__call__` の繰り返しの頭。世界が終わったか (`WorldHasEnded`)、`reason_to_stop` (失敗の連続、巡りの上限) を問うてから、`_play_one_round` |
| `OpenRound` | `TurnRounds.open_round`。`waiting` を `WaitingPeople.woken_after` で起こす。手番 (`due`) は、手が空いていて待っていない人と、行為の途中で呼ばれている人。`held` を空にし、`addressed` を `due` に絞る |
| `r \in [People -> Readiness]` | `CheckReadinessToAct` の結果。移動の途中 (`TravellingBetweenSpots`) と動けない (`UnableToAct`) は `"unable"` にまとめた |
| `choosing' = d` | `BeingTurnSteps.begin_choosing`。並べて考えるときも 1 人ずつ考えるときも、巡りの頭で全員の場面を組み、全員を考えている人にする |
| `TakeTurn` の `p \in choosing` | 考え終わった人。並べて考えるときは `as_completed` の順で、考えている人の誰からでも。1 人ずつ考えるとき (`FirstRemaining`) は、まだ考えている人のうち `due` の並びの先頭。断られた人は考えている人から外れるので、次の人に進む |
| `RefuseTurn` | `BeingTurnSteps.take_turn` が `ActionChoosingRefusedForPayment` を受けて `TurnRefusedForPayment` を返し、`PlayRounds` が `TurnRounds.leave_turn_due` を呼ぶ。考えるのをやめさせ、預かった観測を渡す。手番を終えず、失敗も数えず、世界にも触れない |
| `StopForRefusal` | 巡りの全員の返事が返ったあと、断られた人がいれば、`PlayRounds._play_one_round` が巡りを閉じずに `PlayStopped(ChoosingRefusedForPayment(...))` を返す。`GameWorldPlay._stopped_as` は中断にする |
| `refused` | この巡りで断られ、手番が残っている人。コードには対応する欄が無く、`OpenRound` の `due` から `finished` を引いた残りに当たる |
| `TakeTurn` の `emit`、`q`、`wk`、`cl`、`ended` | `_carry_out` で世界が出す観測を、1 人に 1 つまで。`wants_wake` と `addressed_to_self` を持つ。手を打った本人に届くこともある (自分の行為で別の場所へ移され、着いた場面を見る、など)。本人はもう考えていないので、すぐに渡る。自分の行為で自分に届いた呼びかけと目立つ出来事は、次の手番を約束しない。観測と世界の終わりは、手を打った (`Acted` / `Waited`) ときだけ。`ChoseNoAction` と `ChoiceFailed` では世界に触れない。`ChoiceFailed` になるのは LLM の呼び出しの失敗 (`ActionChoosingCallFailed`) だけで、ほかの例外は run を止める |
| `isHeld` / `passedNow` | `TurnRounds.notice_observation`。考えている人宛てなら預け、そうでなければ `_pass_on` |
| `TakeTurn` の後半 | `TurnRounds.finish_turn`。`finish_choosing`、`addressed` から本人を外す、結果ごとの待ちと失敗の数え、預かった観測を渡す (`_pass_on`) の順 |
| `outcome = "waited"` | `Waited`。`WaitingPeople.started(person, current, WAITING)` |
| `failedCount`、`waitsAfterFailing` | `FailuresByPerson`。`FailuresBeforeWaiting` 回続けて失敗したら待つ |
| `streak`、`streakRounds`、`givenUp` | `ChoiceFailureStreak`。人を問わず `FailuresToGiveUp` 回続き、`RoundsToGiveUp` の巡りにまたがったら止める。一度決めたら消えない |
| `phase' = "stopping"` (巡りの途中) | `PlayRounds._play_one_round` が `PlayStopped(reason, turns.let_go())` を返す |
| `LetEveryoneStopChoosing` | `EndPlaySession` が、環境を離れさせる前に呼ぶ `TurnRounds.let_everyone_stop_choosing`。`finish_turn` は呼ばないので、手番を終えた人も失敗の数えも変わらない。コードは巡りの切れ目で終わったときにも呼ぶ。そのとき預かりは無いので、モデルの `StopBetweenRounds` は直接 `"stopped"` へ進む |
| `CloseRound` | `TurnRounds.close_round` と、時間を進めること (`AcceptWorldTimePassage`) を 1 つの確定で行う。時間を進めたあとの片付けで世界が終わることがあり、誰か 1 人に観測が 1 つ届くことがある。そのとき考えている人はいないので、観測はそのまま渡る |
| `Resume`、`roundLimit` | `_resumable_from` の確かめのあとの `ResumePlaySession` と `TurnRounds.resume`。断られた人の手番が残っていれば、`TurnRounds.take_up_round` が巡りを開き直さずに続け、その人たちだけが考える (`phase' = "open"`)。考える場面を組み直すので、その人たちへの呼びかけと目立つ出来事は、続きの手番で受け取ったことにする (`calledPending`、`wokenPending` から外す)。上限を、閉じた巡りに `MaxRounds` を足した数へ延ばす。諦めて止めた巡りなら、`ChoiceFailureStreak` と `FailuresByPerson` を空にし、失敗で入った待ちを消す (`WaitingPeople.without_waits_for`)。環境に入り直すことは省いた |
| `waitingAfterFailing` | `WaitingSince.reason` が `WAITING_AFTER_CHOICES_KEPT_FAILING` の人 |
| `MaxResumes` | 続きから回す回数の上限 |
| `skippedFree`、`calledPending`、`callMissed`、`wokenPending`、`wakeMissed`、`uncalledTurn`、`restLeft`、`restCutShort`、`unableTurn`、`restReason`、`skippedWithoutReason`、`passedWhileChoosing`、`justResumed`、`everChoseToWait`、`someoneChose`、`gaveUpWithinOneRound`、`stillSkippedAfterResuming` | モデルだけの記録。性質を書くために使う |

### 省いたもの

- **大きさ**: 人は 2 人、巡りは 4 つまで、観測は全部で 3 つまで。`at_once_three_people.cfg` は、人 3 人、巡り 3 つまで、観測 2 つまで。2 人では、相手が 1 人しかいないので、1 人に観測が 2 つ預かられる状態に届かない。`resuming_at_once.cfg` と `resuming_one_by_one.cfg` は、人 2 人、巡り 3 つまで、観測 2 つまでで、一度だけ続けてさらに巡り 3 つまで。`one_by_one_longer_rest.cfg` は、観測 2 つまで。
- **数の決まり**: コードと違う値で小さくした。比も保っていない。

  | 決まり | モデル | コード |
  |---|---|---|
  | 待つ人を起こす巡り数 (`WakeAfter`) | 1 (`one_by_one_longer_rest.cfg` は 2) | `PLAY_WAKE_WAITING_AFTER_ROUNDS`。profile では 3 |
  | 止める失敗の連続 (`FailuresToGiveUp`) | 3 回 (`resuming_*.cfg` は 1 回) | 8 回 |
  | 失敗の連続がまたがる巡り数 (`RoundsToGiveUp`) | 2 巡り | 2 巡り |
  | 待たせる失敗の回数 (`FailuresBeforeWaiting`) | 2 回 | 3 回 |

- **手を打った本人に返る、行動の結果と知らせと警告 (`ReceiveActionTaken`) は省いた。** 巡りに預けずに渡すので、預かりに関わらない。
- **覚えた名前を名簿に入れること (`HandLearnedNameToBeing`) は省いた。** 観測ではなく、巡りに預けずに、考えている最中の人の名簿にもすぐ入る。
- **続きから回すことは、`resuming_*.cfg` の 2 つでだけ見る。** ほかの設定は `MaxResumes = 0` で、止まったら終わり。中断と終わりは分けていない。違うのは環境を離れるかどうかで、巡りには関わらない。
- **観測の数を絞った。** 1 つの手が出す観測は 1 つまでにした。観測の中身と順も省いた。預かった観測は本人の手のあとで渡されるので、本人の手で起きた新しい観測より後に届くことがある。順は、Being の短期記憶が出来事の順 (`OccurrenceOrder`) で並べ直す。
- **巡りの途中の例外は省いた。** 場面を組めないときと、選んだ手を記憶に残せないときも、その人の失敗には数えず、例外として run を止める。預かりは渡されない (F1 の節の終わり)。
- **続けて選べなかった人が待つことは、性質にしていない。** モデルには入れている。待ち始めたかどうかを決めるには、コードと同じ数え方で失敗を数えるしかなく、独立に書けないため。`RestEndsOnlyForAReason` が見るのは、自分で待つと決めた人だけ。
- **いつ失敗の連続で止めるかは、性質にしていない。** 1 つの巡りの中の失敗だけでは諦めないことだけを見る。モデルには入れているので、ほかの性質と混ざる順は確かめている。止めるかどうかは、考え終わった順で変わる。たとえば、ある巡りでハルが失敗し、ミオが選べたとする。ミオが後に終われば、連続は切れる。ハルが後に終われば、連続は 1 から続く。これは決まりそのもので、正しい答えをコードと独立に書けないため。
- **支払いの断りを失敗に数えないことは、性質にしていない。** `RefuseTurn` は数えを変えないが、数えないことを独立に書けないため。捕まえるのは単体の試験 (`tests/play_session/application/test_play_rounds.py` の `test_transient_failure_in_the_same_round_is_still_counted`)。
- **続けるときに失敗の数えを消すことは、モデルでは捕まらない。** `Resume` で `streak` や `failures` を消し忘れても、続きから回す 2 つの設定はどちらも通る。捕まえるのは単体の試験 (`tests/play_session/domain/test_turn_rounds.py` の `test_rounds_resumed_after_giving_up_count_failures_from_the_start` と `test_rounds_resumed_after_giving_up_count_each_persons_failures_from_the_start`)。

## 範囲

人 2 人、巡り 4 つ、観測 3 つまでを、並べて考える場合と 1 人ずつ考える場合で、すべてたどる。`one_by_one_longer_rest.cfg` は 1 人ずつ考える場合だけを、`at_once_three_people.cfg` は並べて考える場合だけを、上の「大きさ」の範囲でたどる。これより大きな run での振る舞いは保証しない。

`--mutants` の 39 個の変異は、待つ人を巡りの数で起こすことと目立つ出来事で起こすこと、待つと決めた人を早く起こさないこと、動けない人に手番を回さないこと、待つ理由の無い人を飛ばさないこと、考えている最中の人に渡さないこと、世界が終わったあとに巡りを始めないこと、呼ばれたときの手番、呼びかけを持ち越さないこと、預かりの受け渡し、観測を 2 回渡さないことと捨てないこと、2 つ以上預かった観測をすべて渡すこと、止まるときに残りの人の考えるのをやめさせてから預かりを渡すこと、失敗の連続では巡りの途中で止まらないこと、続けるときに諦めた印・失敗がまたがった巡り・失敗で入った待ちを消すこと、続けるときに自分で決めた待ちを残すこと、続けるときに上限を延ばすこと、世界が終わった run を続けないこと、止まらなくなる状態、自分の行為で自分に届いた呼びかけ、失敗の連続が切れること、断られた人に預かった観測を渡すこと、断られた人の手番を残すこと、続きでその手番の人に考えさせること、続きで手を打った人に考えさせないこと、手番の残った巡りを閉じないこと、1 人ずつ考えるときに断られた人を飛ばすこと、をそれぞれ落とす。何回失敗したら止めるかを落とす変異は無い。上の「省いたもの」のとおり、その数は性質にしていない。

性質を足したら、それを破る変異も足す。失敗の連続で止まるときに預かりが無いことを見る性質 (いまは無い) は、はじめ 2 人の設定に足したとき、通っていたが何も確かめていなかった。変異が捕まらないことで分かった。

## 本当の不具合か、モデルの誤りか

`FAIL` が出たら、反例を `/statechart` で読み、上の対応表を使って 1 手ずつコードに戻す。

- **モデルの誤り**: 反例のある 1 手に当たるコードが無い場合、またはコードではまとめて起きる 2 つの手がモデルでは分かれている場合。モデルを直す。
- **本当の不具合**: どの 1 手もコードで起こせる場合。モデルや性質を弱めて通さない。F1 を見つけたときのように、本物の `TurnRounds` を順に呼ぶ短い再現を作って確かめ、報告する。

モデルを書き換えたら、必ず `--mutants` まで回す。ある手で、変えた変数を `UNCHANGED` にも書いてしまうと、その手は一度も起きなくなる。検査は通るが、何も確かめていない。この形の誤りは `--mutants` でしか見つからない。

性質を足すときは、コードの更新をそのまま写した記録で書かない。写すと、コードとモデルが同じ形で間違えたときに気づけない。

## 意図してコードを変えたとき

1. 変えた関数に当たるモデルの部分を、対応表で探して直す。新しい手や状態が増えたら、対応表に行を足す。
2. `check.sh --mutants` を回す。`STALE` が出たら、その変異をモデルの新しい文に合わせて直す。
3. 通ったら、モデルがコードを写していることを読み直して確かめ、`sync commit:` を今の commit に進める。

## Setup

TLC の入れ方は `.claude/skills/memory-writing-model/SKILL.md` の Setup と同じ。v1.7.4 を使う。
