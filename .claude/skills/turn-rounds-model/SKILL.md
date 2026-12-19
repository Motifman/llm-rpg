---
name: turn-rounds-model
description: ターンの巡り (TurnRounds、BeingsTakingTurnsAtOnce / OneByOne、PlayRounds) を TLA+ のモデルで検査する。並べて考えた手が考え終わった順に確定するときの、観測の預かりと受け渡し、待つ人の起こし方、行為の途中の人への呼びかけ、巡りの途中で止まること、を全部の順でたどる。この流れのコードを変えたとき、または手番や観測が抜ける・重なるという疑いを確かめるときに使う。
---

# ターンの巡りのモデル検査

## 何を守っているか

- **観測は 2 回渡されない** (`NoObservationPassedTwice`)。同じ出来事が、本人の記憶に 2 回入らない。
- **起きた観測は、渡されているか、預かられているかのどちらか** (`EveryObservationIsPassedOrHeld`)。途中で捨てられない。預かったまま run が止まる場合 (F1) は、この性質では破れない。`NothingHeldWhenStopped` で見る。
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
- **失敗の連続で止まるときは、預かっている観測が無い** (`OnlyTheWorldEndingLeavesObservationsHeld`)。預かりが残ったまま止まるのは、世界が終わったときだけ。F1 が起きる範囲を決めている。
- **止まらなくなる状態が無い。** TLC の deadlock 検査で見る。巡りが閉じられない、誰も手を打てない、といった状態のこと。

並べて考える (`BeingsTakingTurnsAtOnce`) と、手は考え終わった順に確定する。その順によって、誰の観測を預かるか、誰が待つか、いつ止まるかが変わる。順の組み合わせをすべてたどるため、TLC (TLA+ のモデル検査器) を使う。

モデルは [formal/turn_rounds/TurnRounds.tla](../../../formal/turn_rounds/TurnRounds.tla) にある。呼びかけの 2 つの性質と、起こすことの性質は、コードの `addressed` と `waiting` の更新を写さずに書いた。「場面を組んだか」(`promptBuilt`)、「呼ばれたか」(`calledPending`)、「目立つ出来事があったか」(`wokenPending`) という、モデルだけの記録から決めている。休みの性質も、`waiting` が覚えている巡りの番号を見ずに、残りの休みの数 (`restLeft`) を数え下ろして決めている。`calledPending` と `wokenPending` は観測が起きたときに付け、預かりや受け渡しの結果は見ない。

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

sync commit: 0daead014fa59a6ee373665c078e7736a61b56cb

モデルが上のコードを写していることは、この commit で確かめた。sync commit を新しい commit に進めてよいのは、コードを読み直して、モデルと合っていると確かめたときだけ。PR は squash でマージされ、ブランチのコミットは `main` に残らない。sync commit には、マージしたあとの `main` のコミットを書く。

## 回し方

```bash
formal/turn_rounds/check.sh            # 7 つの設定。40 秒ほど
formal/turn_rounds/check.sh --mutants  # 加えて、わざと壊したモデル 22 個が捕まることも確かめる。60 秒ほど
```

同時に 2 つ回さない。ログと TLC の作業用の置き場所 (`out/`) を共有しているので、正しいモデルでも `FAIL ... got error` になることがある。

| 行 | 意味 |
|---|---|
| `OK at_once.cfg twelve-safety-properties holds` | 並べて考えるとき、上の性質のうち `OnlyTheWorldEndingLeavesObservationsHeld` を除く 12 個が成り立ち、止まらなくなる状態も無い |
| `OK at_once_three_people.cfg twelve-safety-properties holds` | 3 人で並べて考えるときも同じ。1 人に観測が 2 つ預かられる状態は、この設定で見る |
| `OK one_by_one.cfg twelve-safety-properties holds` | 1 人ずつ考えるときも同じ。預かりが起きないので、`NoObservationPassedTwice`、`NothingHeldBetweenRounds`、`NothingIsPassedWhileChoosing` はこの設定では破れようがない |
| `OK one_by_one_longer_rest.cfg twelve-safety-properties holds` | 待つ人を起こす巡り数が 2 のときも同じ。1 のままでは、巡り数の設定を見ずに起こす誤りが見えない |
| `OK held_when_stopped.cfg NothingHeldWhenStopped violated` | 巡りの途中で止まると、預かった観測が渡されない (F1)。F1 が直るまでは、violated が期待どおりの結果 |
| `OK held_when_stopped_at_round_end.cfg NothingHeldWhenStopped holds` | 止める理由が出ても巡りを閉じてから止めれば、預かった観測は残らず、捨てられもしない。F1 では採らず、F2 の失敗の連続で止まるときに採った形 |
| `OK held_when_giving_up.cfg OnlyTheWorldEndingLeavesObservationsHeld holds` | 失敗の連続で止まるときは、預かった観測は残らない。3 人の設定で確かめる |
| `FAIL ... got deadlock` | 止まらなくなる状態がある。反例は `formal/turn_rounds/out/<設定>.log` |
| `FAIL ...` | 期待と違う。反例は `formal/turn_rounds/out/<設定>.log` |
| `covered code changed since sync commit ...` | 対象のコードが変わった。モデルがまだ合っているかを確かめる |

TLC の結果は pstack の `/statechart` で読む。無ければログをそのまま読む。違反の反例も、通ったときの状態のつながりも扱える。違反は、最短の経路としてふつうの言葉で出る。

## 見つかっていること

### F1: 巡りの途中で止まると、まだ考えていた人に預けた観測が渡されない

Issue: https://github.com/Motifman/llm-rpg/issues/2432

新しい世界の実際の run は、すべて並べて考える (`GameWorldPlay` の `turns_at_once` の既定は `True`)。1 人ずつ考えるのは fuzz のスクリプトだけ。`LLM_TURN_PARALLEL_WORKERS` は、同時に考える数の上限を決めるだけで、`begin_choosing` は場面を組めた全員を考えている人にする。そのため、誰かの手で世界が終わる run なら、どれでも起こりうる。

`held_when_stopped.cfg` の反例は、次の順で起きる。

1. 巡りが開き、ハルとミオが一緒に考え始める (`begin_choosing`)。
2. ハルが先に考え終わり、手を打つ。その手で起きた出来事は、まだ考えているミオ宛てなので預かる (`notice_observation` → `ObservationsHeldWhileChoosing.hold`)。
3. ハルの手番が終わる (`finish_turn`)。その手で世界が終わったので、`PlayRounds` は巡りの途中で止まる。残りの手は `let_go` で捨てる。
4. ミオに預けた観測は、`finish_turn` が呼ばれないので渡されない。run は `ENDED` で止まる (`EndPlaySession` は Being を環境から離すだけで、預かりに触れない)。観測が Being の短期記憶に入る道は `ObservationPassedOnEvent` だけなので、環境を離れるときの書き起こしにも入らない。

本物の `GameWorldPlay` でも同じことが起きる。`station_drill_v2` で、11 件の点検が済んだ所から始め、モリが先に考え終わって 12 件目を終えると、クルーの勝ちが決まって世界が終わる。まだ考えていた 7 人宛ての結末の知らせ (クルーには「…クルーの勝ちだ。」、インポスターには「…インポスターの負けだ。」) は `held` に残り、7 人の短期記憶にもエピソードにも入らない。同じ場面を 1 人ずつ考える形で回すと、8 人とも覚える。

次の場合には起きない。

- **選べない失敗が続いて止まったとき。** 観測は、手を打てた人の手番からしか出ない。手を打てると失敗の連続は切れ、その巡りの中の失敗だけでは 2 つの巡り (`_ROUNDS_TO_GIVE_UP`) にまたがらないので、その巡りでは止まらない。止まる巡りでは、それまでに誰も手を打てていないので、預かるものが無い。
- **時間を進めたあとに世界が終わったとき。** 考えている人がいないので、観測はそのまま渡る。
- **1 人ずつ考えるとき。** 手を打つ人のほかに、考えている人がいない。

巡りの途中で例外が上がった場合も、`PlayRounds` が `let_go` してから例外を上げ直し、`stop` は呼ばれないので、同じように預かりは渡されない。この経路はモデルに無い。止め方が残らないので、続きから回すのは `ResumeRefusedError` で断られる。

世界の結末につながる出来事ほど、まだ考えていた人の記憶から抜ける。

**決まったが、まだ直していない。** run が終わるとき、預かった観測を、手を打たせずに、向けられた人へすべて渡してから、環境を離れさせる。巡りを閉じてから止める形は採らない。決まったことの全文は Issue #2432 のコメントにある。直したら、モデルにも、止まるときに預かりを渡す手を足し、`held_when_stopped.cfg` の期待を `holds` に変える。預かりは `TakeTurn` の中では渡さず、残りの人に考えるのをやめさせたあとの、別の手で渡す。`TakeTurn` に入れると、まだ考えている人に渡したと数えるので、正しい直し方でも `NothingIsPassedWhileChoosing` が破れる。

### F2: 巡りの途中で止めた run は、続きから回せない

Issue: https://github.com/Motifman/llm-rpg/issues/2433

モデルにはしていない。本物の `GameWorldPlay` を止めて開き直し、確かめた。

- **選べない失敗が続いて止まったとき** (`ChoosingKeptFailing`): `given_up_on` は `finish_turn` の中でしか変わらず、`close_round` より前に問われる。そのため、必ず巡りが開いたまま `ENDED` になる。
- **手のあとで世界が終わったとき**: 同じく、巡りが開いたまま `ENDED` になる。
- **時間を進めたあとの片付け (`AcceptWorldTimePassage`) で世界が終わったとき**: 巡りは閉じている。続きから回すと全員が入り直すが、`PlayRounds` が最初の問いで `WorldEnded` を返し、ターンは 1 つも回らずに、全員がまた環境を離れる。
- **巡りが開いたままの run を続きから回したとき**: `_resumable_from` の確かめは通る (記録の印は巡りを閉じたときに付く)。そのあと `TurnRounds.resume` が `RoundLeftOpenException` で落ちる。`ResumeRefusedError` のような、はっきりした断りにはならない。1 つ目の巡りで止まった run だけは、Being の側に印がまだ無いので、`_resumable_from` が「閉じた巡りの数が合わない」と断る。巡りが開いているという本当の理由は伝わらない。
- **仮に巡りが閉じていても**: `ChoiceFailureStreak.given_up_on` は一度決めると消えない。続きから回しても、最初の `reason_to_stop` ですぐまた止まる。

provider の障害で失敗が続いて止まった run を、別の provider で続きから回す、という使い方は、いまはできない。

**決まったが、まだ直していない。** 失敗の連続で止まるときは、その巡りを閉じてから止め、続きから回すときに失敗の数えを消す。F1 と違い、その巡りの残りの人の選択は待ち、選べた人は手を打つ。世界が終わった run は、入り直す前に `_resumable_from` で断る。決まったことの全文は Issue #2433 のコメントにある。`StopsMidRound` は、世界の終わりと失敗の連続をまとめて切り替えるので、直すときは 2 つに分ける。

## モデルとコードの対応

| モデル | コード |
|---|---|
| `phase = "between"` → `StopBetweenRounds` / `OpenRound` | `PlayRounds.__call__` の繰り返しの頭。世界が終わったか (`WorldHasEnded`)、`reason_to_stop` (失敗の連続、巡りの上限) を問うてから、`_play_one_round` |
| `OpenRound` | `TurnRounds.open_round`。`waiting` を `WaitingPeople.woken_after` で起こす。手番 (`due`) は、手が空いていて待っていない人と、行為の途中で呼ばれている人。`held` を空にし、`addressed` を `due` に絞る |
| `r \in [People -> Readiness]` | `CheckReadinessToAct` の結果。移動の途中 (`TravellingBetweenSpots`) と動けない (`UnableToAct`) は `"unable"` にまとめた |
| `choosing' = IF AtOnce THEN d ELSE {}`、`promptBuilt` | `_TurnsAtOnce.__iter__` は、巡りの頭で全員の場面を組み、`begin_choosing` で全員を考えている人にする。`_TurnsOneByOne` は 1 人ずつ組む |
| `BeginChoosingAlone` | `_TurnsOneByOne._take_turn` の `command_for` と `begin_choosing((person,))`。順は `due` の並び |
| `TakeTurn` の `p \in choosing` | `as_completed` で考え終わった人。並べて考えるときは、考えている人の誰からでも |
| `TakeTurn` の `emit`、`q`、`wk`、`cl`、`ended` | `carry_out` で世界が出す観測を、1 人に 1 つまで。`wants_wake` と `addressed_to_self` を持つ。手を打った本人に届くこともある (自分の行為で別の場所へ移され、着いた場面を見る、など)。本人はもう考えていないので、すぐに渡る。自分の行為で自分に届いた呼びかけと目立つ出来事は、次の手番を約束しない。観測と世界の終わりは、手を打った (`Acted` / `Waited`) ときだけ。`ChoseNoAction` と `ChoiceFailed` では世界に触れない。`ChoiceFailed` になるのは LLM の呼び出しの失敗 (`ActionChoosingCallFailed`) だけで、ほかの例外は run を止める |
| `isHeld` / `passedNow` | `TurnRounds.notice_observation`。考えている人宛てなら預け、そうでなければ `_pass_on` |
| `TakeTurn` の後半 | `TurnRounds.finish_turn`。`finish_choosing`、`addressed` から本人を外す、結果ごとの待ちと失敗の数え、預かった観測を渡す (`_pass_on`) の順 |
| `outcome = "waited"` | `Waited`。`WaitingPeople.started(person, current, WAITING)` |
| `failedCount`、`waitsAfterFailing` | `FailuresByPerson`。`FailuresBeforeWaiting` 回続けて失敗したら待つ |
| `streak`、`streakRounds`、`givenUp` | `ChoiceFailureStreak`。人を問わず `FailuresToGiveUp` 回続き、`RoundsToGiveUp` の巡りにまたがったら止める。一度決めたら消えない |
| `phase' = "stopped"` (巡りの途中) | `PlayRounds._play_one_round` が `PlayStopped(reason, turns.let_go())` を返す |
| `CloseRound` | `TurnRounds.close_round` と、時間を進めること (`AcceptWorldTimePassage`) を 1 つの確定で行う。時間を進めたあとの片付けで世界が終わることがあり、誰か 1 人に観測が 1 つ届くことがある。そのとき考えている人はいないので、観測はそのまま渡る |
| `StopsMidRound` | 巡りの途中で止まるか。いまのコードは止まる (`TRUE`)。`FALSE` は、止める理由が出ても巡りを閉じてから止める。F1 では採らず、F2 の失敗の連続で止まるときに採った形 |
| `skippedFree`、`calledPending`、`promptBuilt`、`callMissed`、`wokenPending`、`wakeMissed`、`uncalledTurn`、`restLeft`、`restCutShort`、`unableTurn`、`restReason`、`skippedWithoutReason`、`passedWhileChoosing` | モデルだけの記録。性質を書くために使う |

### 省いたもの

- **大きさ**: 人は 2 人、巡りは 4 つまで、観測は全部で 3 つまで。`at_once_three_people.cfg` と `held_when_giving_up.cfg` は、人 3 人、巡り 3 つまで、観測 2 つまで。2 人では、相手が 1 人しかいないので、1 人に観測が 2 つ預かられる状態に届かない。失敗の連続で止まるときの順も、手を打つ人、観測を預かる人、失敗する人の 3 人がそろわないと起きない。`one_by_one_longer_rest.cfg` は、観測 2 つまで。
- **数の決まり**: コードと違う値で小さくした。比も保っていない。

  | 決まり | モデル | コード |
  |---|---|---|
  | 待つ人を起こす巡り数 (`WakeAfter`) | 1 (`one_by_one_longer_rest.cfg` は 2) | `PLAY_WAKE_WAITING_AFTER_ROUNDS`。profile では 3 |
  | 止める失敗の連続 (`FailuresToGiveUp`) | 3 回 (`held_when_giving_up.cfg` は 1 回) | 8 回 |
  | 失敗の連続がまたがる巡り数 (`RoundsToGiveUp`) | 2 巡り | 2 巡り |
  | 待たせる失敗の回数 (`FailuresBeforeWaiting`) | 2 回 | 3 回 |

- **手を打った本人に返る、行動の結果と知らせと警告 (`ReceiveActionTaken`) は省いた。** 巡りに預けずに渡すので、預かりに関わらない。
- **覚えた名前を名簿に入れること (`HandLearnedNameToBeing`) は省いた。** 観測ではなく、巡りに預けずに、考えている最中の人の名簿にもすぐ入る。
- **巡りの上限での中断と、続きから回すことは省いた。** 巡りの切れ目でしか起きないので、預かりは無い。
- **観測の数を絞った。** 1 つの手が出す観測は 1 つまでにした。観測の中身と順も省いた。預かった観測は本人の手のあとで渡されるので、本人の手で起きた新しい観測より後に届くことがある。順は、Being の短期記憶が出来事の順 (`OccurrenceOrder`) で並べ直す。
- **巡りの途中の例外は省いた。** 場面を組めないときと、選んだ手を記憶に残せないときも、その人の失敗には数えず、例外として run を止める。F1 と同じく、預かりが渡されない。
- **続けて選べなかった人が待つことは、性質にしていない。** モデルには入れている。待ち始めたかどうかを決めるには、コードと同じ数え方で失敗を数えるしかなく、独立に書けないため。`RestEndsOnlyForAReason` が見るのは、自分で待つと決めた人だけ。
- **いつ失敗の連続で止めるかは、性質にしていない。** 止まったときに預かりが無いことだけを見る。モデルには入れているので、ほかの性質と混ざる順は確かめている。止めるかどうかは、考え終わった順で変わる。たとえば、ある巡りでハルが失敗し、ミオが選べたとする。ミオが後に終われば、連続は切れる。ハルが後に終われば、連続は 1 から続く。これは決まりそのもので、正しい答えをコードと独立に書けないため。

## 範囲

人 2 人、巡り 4 つ、観測 3 つまでを、並べて考える場合と 1 人ずつ考える場合で、すべてたどる。`one_by_one_longer_rest.cfg` は 1 人ずつ考える場合だけを、3 人の 2 つの設定は並べて考える場合だけを、上の「大きさ」の範囲でたどる。これより大きな run での振る舞いは保証しない。

`--mutants` の 22 個の変異は、待つ人を巡りの数で起こすことと目立つ出来事で起こすこと、待つと決めた人を早く起こさないこと、動けない人に手番を回さないこと、待つ理由の無い人を飛ばさないこと、考えている最中の人に渡さないこと、世界が終わったあとに巡りを始めないこと、呼ばれたときの手番、呼びかけを持ち越さないこと、預かりの受け渡し、観測を 2 回渡さないことと捨てないこと、2 つ以上預かった観測をすべて渡すこと、止まらなくなる状態、自分の行為で自分に届いた呼びかけ、失敗の連続が切れること、をそれぞれ落とす。何回失敗したら止めるかを落とす変異は無い。上の「省いたもの」のとおり、その数は性質にしていない。

性質を足したら、それを破る変異も足す。`OnlyTheWorldEndingLeavesObservationsHeld` は、はじめ 2 人の設定に足したとき、通っていたが何も確かめていなかった。変異が捕まらないことで分かった。

## 本当の不具合か、モデルの誤りか

`FAIL` が出たら、反例を `/statechart` で読み、上の対応表を使って 1 手ずつコードに戻す。

- **モデルの誤り**: 反例のある 1 手に当たるコードが無い場合、またはコードではまとめて起きる 2 つの手がモデルでは分かれている場合。モデルを直す。
- **本当の不具合**: どの 1 手もコードで起こせる場合。モデルや性質を弱めて通さない。F1 のように、本物の `TurnRounds` を順に呼ぶ短い再現を作って確かめ、報告する。

モデルを書き換えたら、必ず `--mutants` まで回す。ある手で、変えた変数を `UNCHANGED` にも書いてしまうと、その手は一度も起きなくなる。検査は通るが、何も確かめていない。この形の誤りは `--mutants` でしか見つからない。

性質を足すときは、コードの更新をそのまま写した記録で書かない。写すと、コードとモデルが同じ形で間違えたときに気づけない。

## 意図してコードを変えたとき

1. 変えた関数に当たるモデルの部分を、対応表で探して直す。新しい手や状態が増えたら、対応表に行を足す。
2. `check.sh --mutants` を回す。`STALE` が出たら、その変異をモデルの新しい文に合わせて直す。
3. 通ったら、モデルがコードを写していることを読み直して確かめ、`sync commit:` を今の commit に進める。

## Setup

TLC の入れ方は `.claude/skills/memory-writing-model/SKILL.md` の Setup と同じ。v1.7.4 を使う。
