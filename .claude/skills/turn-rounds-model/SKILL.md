---
name: turn-rounds-model
description: ターンの巡り (TurnRounds、BeingsTakingTurnsAtOnce / OneByOne、PlayRounds) を TLA+ のモデルで検査する。並べて考えた手が考え終わった順に確定するときの、観測の預かりと受け渡し、待つ人の起こし方、行為の途中の人への呼びかけ、巡りの途中で止まること、を全部の順でたどる。この流れのコードを変えたとき、または手番や観測が抜ける・重なるという疑いを確かめるときに使う。
---

# ターンの巡りのモデル検査

## 何を守っているか

- **観測は 2 回渡されない** (`NoObservationPassedTwice`)。同じ出来事が、本人の記憶に 2 回入らない。
- **巡りの切れ目では、預かっている観測が無い** (`NothingHeldBetweenRounds`)。`TurnRounds.open_round` は、預かりを空にしてから巡りを始める。注記の「ここで捨てるものは無い」が、実際に成り立つかを見る。
- **待っている人は、`wake_waiting_after` の巡り数を超えて飛ばされない** (`WaitingIsBounded`)。手が空いている人が、いつまでも手番を待たされない。
- **行為の途中の人に向けた呼びかけで、次の巡りに手番が回る** (`CallGivesTheNextTurn`)。呼びかけが選んでいるあいだに届いて預かられても、その人の手番が終わったときに消えない。
- **止まらなくなる状態が無い。** TLC の deadlock 検査で見る。巡りが閉じられない、誰も手を打てない、といった状態のこと。

並べて考える (`BeingsTakingTurnsAtOnce`) と、手は考え終わった順に確定する。その順によって、誰の観測を預かるか、誰が待つか、いつ止まるかが変わる。順の組み合わせをすべてたどるため、TLC (TLA+ のモデル検査器) を使う。

モデルは [formal/turn_rounds/TurnRounds.tla](../../../formal/turn_rounds/TurnRounds.tla) にある。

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
- `src/ai_rpg_world/experiment/infrastructure/game_world_play.py` (`_stopped_as` と、止めたあとの流れ)

sync commit: e979930c19cd6e2b4e300039b29869ba722d6582

モデルが上のコードを写していることは、この commit で確かめた。sync commit を新しい commit に進めてよいのは、コードを読み直して、モデルと合っていると確かめたときだけ。PR は squash でマージされ、ブランチのコミットは `main` に残らない。sync commit には、マージしたあとの `main` のコミットを書く。

## 回し方

```bash
formal/turn_rounds/check.sh            # 3 つの設定。数秒
formal/turn_rounds/check.sh --mutants  # 加えて、わざと壊したモデル 6 つが捕まることも確かめる。数秒
```

| 行 | 意味 |
|---|---|
| `OK at_once.cfg four-safety-properties holds` | 並べて考えるとき、上の 4 つの性質が成り立ち、止まらなくなる状態も無い |
| `OK one_by_one.cfg four-safety-properties holds` | 1 人ずつ考えるときも同じ |
| `OK held_when_stopped.cfg NothingHeldWhenStopped violated` | 巡りの途中で止まると、預かった観測が渡されない (F1)。F1 が直るまでは、violated が期待どおりの結果 |
| `FAIL ... got deadlock` | 止まらなくなる状態がある。反例は `formal/turn_rounds/out/<設定>.log` |
| `FAIL ...` | 期待と違う。反例は `formal/turn_rounds/out/<設定>.log` |
| `covered code changed since sync commit ...` | 対象のコードが変わった。モデルがまだ合っているかを確かめる |

TLC の結果は `/statechart` で読む。違反の反例も、通ったときの状態のつながりも扱える。違反は、最短の経路としてふつうの言葉で出る。

## 見つかっていること

### F1: 巡りの途中で止まると、まだ考えていた人に預けた観測が渡されない

`held_when_stopped.cfg` の反例は、次の順で起きる。並べて考えるとき (`LLM_TURN_PARALLEL_WORKERS` が 1 以上) にだけ起きる。

1. 巡りが開き、ハルとミオが一緒に考え始める (`begin_choosing`)
2. ハルが先に考え終わり、手を打つ。その手で起きた出来事は、まだ考えているミオ宛てなので預かる (`notice_observation` → `ObservationsHeldWhileChoosing.hold`)
3. ハルの手番が終わる (`finish_turn`)。その手で世界が終わったか、選べない失敗が続いたので、`PlayRounds` は巡りの途中で止まる。残りの手は `let_go` で捨てる
4. ミオに預けた観測は、`finish_turn` が呼ばれないので渡されない。run は `ENDED` で止まり、環境を離れるときの書き起こしにも入らない

本物の `TurnRounds` でも同じことが起きる。巡りを開き、ハルとミオに考えさせる。ミオ宛ての「ハルが坑道の奥で倒れた」を預けたまま、ハルの手番を終えて `stop(ENDED)` する。この順で呼ぶと、`ObservationPassedOnEvent` は 1 つも出ず、memento の `held` に観測が残る。

世界の結末につながる出来事ほど、まだ考えていた人の記憶から抜ける。止めるときに、預かった観測を渡すかどうかは、まだ決めていない。

### F2: 結末で止めた run は、続きから回せない

これは、モデルではなくコードを読んで確かめたこと。

- 世界が終わったときと、選べない失敗が続いたときは、どちらも `finish_turn` のあとに巡りの途中で止まる。そのため、必ず巡りが開いたまま `ENDED` になる (`GameWorldPlay._stopped_as`)
- 続きから回すと、`_resumable_from` の確かめは通る。そのあと `ResumePlaySession` の中の `TurnRounds.resume` が、`RoundLeftOpenException` で落ちる。`ResumeRefusedError` のようなはっきりした断りにはならない
- 仮に巡りが閉じていても、`ChoiceFailureStreak.given_up_on` は一度決めると消えない。続きから回しても、最初の `reason_to_stop` ですぐまた止まる

provider の障害で失敗が続いて止まった run を、別の provider で続きから回す、という使い方はできない。それを許すかどうかは、まだ決めていない。

## モデルとコードの対応

| モデル | コード |
|---|---|
| `phase = "between"` → `StopBetweenRounds` / `OpenRound` | `PlayRounds.__call__` の繰り返しの頭。世界が終わったか (`WorldHasEnded`)、`reason_to_stop` (失敗の連続、巡りの上限) を問うてから、`_play_one_round` |
| `OpenRound` | `TurnRounds.open_round`。`waiting` を `WaitingPeople.woken_after` で起こす。手番 (`due`) は、手が空いていて待っていない人と、行為の途中で呼ばれている人。`held` を空にし、`addressed` を `due` に絞る |
| `r \in [People -> Readiness]` | `CheckReadinessToAct` の結果。移動の途中 (`TravellingBetweenSpots`) と動けない (`UnableToAct`) は `"unable"` にまとめた |
| `choosing' = IF AtOnce THEN d ELSE {}` | `_TurnsAtOnce.__iter__` は、巡りの頭で全員の場面を組み、`begin_choosing` で全員を考えている人にする。`_TurnsOneByOne` は 1 人ずつ |
| `BeginChoosingAlone` | `_TurnsOneByOne._take_turn` の `begin_choosing((person,))`。順は `due` の並び |
| `TakeTurn` の `p \in choosing` | `as_completed` で考え終わった人。並べて考えるときは、考えている人の誰からでも |
| `TakeTurn` の `emit`、`q`、`wk`、`cl` | `carry_out` で世界が出す観測を、ほかの人 1 人に 1 つまで。`wants_wake` と `addressed_to_self` を持つ |
| `isHeld` / `passedNow` | `TurnRounds.notice_observation`。考えている人宛てなら預け、そうでなければ `_pass_on` |
| `TakeTurn` の後半 | `TurnRounds.finish_turn`。`finish_choosing`、`addressed` から本人を外す、結果ごとの待ちと失敗の数え、預かった観測を渡す (`_pass_on`) の順 |
| `outcome = "waited"` | `Waited`。`WaitingPeople.started(person, current, WAITING)` |
| `failedCount`、`waitsAfterFailing` | `FailuresByPerson`。`FailuresBeforeWaiting` 回続けて失敗したら待つ |
| `streak`、`streakRounds`、`givenUp` | `ChoiceFailureStreak`。人を問わず `FailuresToGiveUp` 回続き、`RoundsToGiveUp` の巡りにまたがったら止める。一度決めたら消えない |
| `ended` | 手のあとで世界が終わったこと (`WorldHasEnded`) |
| `phase' = "stopped"` (巡りの途中) | `PlayRounds._play_one_round` が `PlayStopped(reason, turns.let_go())` を返す |
| `CloseRound` | `TurnRounds.close_round` と時間を進めること (`AcceptWorldTimePassage`)。1 つの確定 |
| `StopsMidRound` | 巡りの途中で止まるか。いまのコードは止まる (`TRUE`) |
| `skippedFree`、`calledPending`、`callMissed` | モデルだけの記録。性質を書くために使う |

### 省いたもの

- **人は 2 人、観測は 3 つまで、巡りは 4 つまでにした。** 待つ人を起こす巡り数は 1、失敗の連続で止めるのは 3 回・2 巡り、待たせるのは 2 回連続の失敗、と比を保って小さくした。
- **場面を組めなかった人 (`failed_to_prompt`) は省いた。** 考えている人にならないので、観測は預からずにそのまま渡す。
- **手を打った本人に返る知らせ (`ReceiveActionTaken`) は省いた。** 巡りに預けずに渡すので、預かりに関わらない。
- **観測の中身と順は省いた。** 預かった観測は、本人の手のあとで渡される。そのため、本人の手で起きた新しい観測より、後に届くことがある。順は、Being の短期記憶が出来事の順 (`OccurrenceOrder`) で並べ直す。
- **失敗の連続で止めるかどうかは、考え終わった順で変わる。** ある巡りでハルが失敗し、ミオが選べたとする。ミオが後に終われば、連続は切れる。ハルが後に終われば、連続は 1 から続く。これは決まりそのものなので、性質にはしていない。

## 範囲

人 2 人、巡り 4 つ、観測 3 つまでを、並べて考える場合と 1 人ずつ考える場合で、すべてたどる。これより大きな run での振る舞いは保証しない。範囲の中で、待つ・起こす・呼ばれる・失敗が続いて止まる・巡りの途中で止まる、はすべて起きる。それぞれの手が働いていることは、`--mutants` の 6 つの変異がそれぞれの性質を落とすことで確かめた。

## 本当の不具合か、モデルの誤りか

`FAIL` が出たら、反例を `/statechart` で読み、上の対応表を使って 1 手ずつコードに戻す。

- **モデルの誤り**: 反例のある 1 手に当たるコードが無い場合、またはコードではまとめて起きる 2 つの手がモデルでは分かれている場合。モデルを直す。
- **本当の不具合**: どの 1 手もコードで起こせる場合。モデルや性質を弱めて通さない。F1 のように、本物の `TurnRounds` を順に呼ぶ短い再現を作って確かめ、報告する。

モデルを書き換えたら、必ず `--mutants` まで回す。ある手で、変えた変数を `UNCHANGED` にも書いてしまうと、その手は一度も起きなくなる。検査は通るが、何も確かめていない。この形の誤りは `--mutants` でしか見つからない。

## 意図してコードを変えたとき

1. 変えた関数に当たるモデルの部分を、対応表で探して直す。新しい手や状態が増えたら、対応表に行を足す。
2. `check.sh --mutants` を回す。`STALE` が出たら、その変異をモデルの新しい文に合わせて直す。
3. 通ったら、モデルがコードを写していることを読み直して確かめ、`sync commit:` を今の commit に進める。

## Setup

TLC の入れ方は `.claude/skills/memory-writing-model/SKILL.md` の Setup と同じ。v1.7.4 を使う。
