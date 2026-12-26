# 世界と Being の記憶の保存 (SQLite)

世界の状態 (集約と帳簿) は、最初から SQLite に置く。Being の記憶と遊びの進行も、同じ形で SQLite に置く ([Being の記憶と遊びの進行](#being-の記憶と遊びの進行)、#2346)。本番もテストも同じ実装を使い、テストは SQLite のメモリ上の DB (`:memory:`) で回す。メモリだけの実装は持たない。決めた経緯は #2084。

## 決まり

- 1 つの確定の範囲は 1 つのトランザクション。断られたら DB を巻き戻す
- 集約と帳簿は、1 つを 1 行の JSON で持つ。いつも ID で丸ごと読み書きし、中を SQL で検索しない。経過の分析は trace で行う
- 集約は、自分の状態を値で返す操作 (memento) と、そこから作り直す操作を持つ。JSON にするのは infrastructure で、ドメインは保存の仕方を知らない
- 行ごとに、書いたときの形の版を持つ。版が合わない行、知らないキーや足りないキーのある行は、読み捨てずにはっきり止める
- 古い形を新しい形に直す変換は、いまは作らない。ドメインモデルがおおよそ固まり、世界をコードの更新をまたいで続ける必要が出たときに作る
- ドメインイベントは保存しない。確定したら配り、経過は trace に残す

## 表

```sql
CREATE TABLE world (                       -- 1 つの DB に 1 つの世界
    world_id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,                -- 開いたシナリオのパス
    scenario_hash TEXT NOT NULL,           -- 開いたシナリオ (取り込んだ共通の部品を含む) の中身のハッシュ
    storage_version INTEGER NOT NULL       -- ファイル全体の版。表か行の形を変えたら上げる
);

CREATE TABLE world_state (                 -- 集約と帳簿。1 つを 1 行
    kind TEXT NOT NULL,                    -- "person_vitals"、"item"、"world_flags" など
    key TEXT NOT NULL,                     -- 持ち主の ID。世界に 1 つのものは world_id
    version INTEGER NOT NULL,              -- その kind の JSON の形の版
    state TEXT NOT NULL,                   -- memento を JSON にしたもの
    PRIMARY KEY (kind, key)
);
```

- 状態が変わったら、その集約の行を上書きする (行を足さない)。書き出すのは、範囲の中で引いた集約の行だけ。世界に 1 つの集約 (居場所、行為の記録、旗) は、変わるたびに世界全体の分の 1 行を書き直す。今の人数 (4〜20 人) なら数 KB で、重くなったら集約の分け方をドメインの決まりとして見直す
- 世界を開き直すとき、`scenario_hash` が今のシナリオの中身と違えば止める。集約は宣言を ID で指しているので、宣言が変わった世界を読むと、指す先がずれる
- `storage_version` が今のコードと違っても止める。行の形を変えるときは、行の版と一緒にこれも上げる。行の版は、その行を初めて引くときまで見ないので、行の版だけだと、続きから回した run が LLM を呼んだあとで落ちる (D2602)

## memento

```python
class PersonVitals(AggregateRoot[PersonVitalsEvent]):
    def memento(self) -> PersonVitalsMemento: ...            # 問い合わせ。値の変わらない形 (frozen dataclass) で状態を返す
    @classmethod
    def from_memento(cls, memento: PersonVitalsMemento, nouns: DeclaredNouns) -> "PersonVitals": ...
        # 宣言は memento に ID で持ち、作り直すときに nouns で確かめる (Item の spec、PassageStates の通路など)
```

- memento の中身は、値オブジェクトと、それをまとめた値の変わらない形だけ。宣言そのものは入れず、ID で持つ
- `from_memento` は、中で読む設計の部分だけを受け取る。設計を読まない集約 (`WorldClock`、`WorldFlags` など) は memento だけ、宣言を確かめる集約は `DeclaredNouns`、`SpotSearchProgress` はその場所で見つけられるものを受け取る (#2119)
- memento と JSON のあいだの変換は `AggregateCodecs` (`persistence/`) が受け持ち、集約の種類 (`kind`) ごとに変換と形の版を登録する。世界の集約の codec と登録 (`GAME_WORLD_CODECS`) は `game_world/infrastructure/persistence/` にある。memento から集約を作り直すのは作業単位の役目
- `from_memento` はイベントを出さない。作り直すことは、世界で何かが起きたことではない
- 帳簿 (`ScenarioProgress`、`MissedNotices`、`SoundsThisTick`、`MonsterSpawnRecords`) も同じ形で持つ

## 作業単位

`WorldSession` は作業単位 (Unit of Work)。1 つの確定の範囲の中で読み込んだ集約を覚えておき、確定するなら変わったものをまとめて書き、取り消すなら何も書かずに捨てる。application は保存の仕方を知らず、次の形だけを知る。

```python
class WorldStore(Protocol):
    def start_world(self, aggregates: Iterable[AggregateWithMemento]) -> None: ...  # 空の世界に始まりの集約を一度だけ書く
    def session(self) -> WorldSession: ...                    # 1 つの確定の範囲を始める
    def read(self, work: Callable[[WorldFacts], R]) -> R: ... # 読むだけで終える。確定しない。変えていたら止める (D2659)

class WorldSession(Protocol):
    def facts(self) -> WorldFacts: ...                       # 条件に渡す読む入口
    def aggregates(self) -> WorldAggregates: ...             # 効果に渡す書き換えの入口
    def clock(self) -> WorldClock: ...                       # 効果には触らせず、ユースケースが直接扱うもの
    def ending(self) -> WorldEnding: ...
    def scenario_progress(self) -> ScenarioProgress: ...
    def latest_actions(self) -> LatestActions: ...
    def people_register(self) -> PeopleRegister: ...
    def attempt_apart(self, work: Callable[[], None]) -> RefusalCode | NoRefusal: ...
        # 範囲の中の小さな範囲。work の中で世界が断ったら (WorldRefusal)、work の書き換えとイベントだけを捨てて断った理由を返す
    def commit(self) -> tuple[DomainEvent, ...]: ...          # 確定し、範囲の中で出たイベントを出た順に返す
    def roll_back(self) -> None: ...
```

SQLite の実装 (`SqliteWorldSession`) は次のように動く。

1. 範囲を始めるときに、トランザクションを始める
2. 集約は、範囲の中で初めて引かれたときに行を読んで作り直し、手元に持つ。同じ範囲でもう一度引かれたら、手元のものを返す。同じ範囲の中で書き換えたものが、すぐ読める
3. 無い集約を引いたら、作らずにドメイン例外にする。読むだけの問い合わせが状態を作ると、巻き戻したときに数が合わなくなる。宣言されたすべての場所・人・集団の決定の分は、世界を開く処理が空で作り、`start_world` で入れる。`start_world` は、集約の行がすでにある世界では断る
4. `commit` は、手元に持った集約の memento を JSON にして書き出し、世界から出た集約の行を消してから、トランザクションを確定する。範囲の中で出たイベントを、出た順に 1 つのまとまりで返す
   - イベントは集約ごとにたまるので、集約をまたいだ順は集めただけでは分からない。`new_event_stamp()` が配る印に、世界の中で増え続ける通し番号を持たせ、`commit` はその番号で並べる。番号は、同じ種類の刺激が重なったときの最後の決め方と、trace を起きた順に読むためのもので、ドメインの決まりは番号に頼らない (perception.md の冒頭)
   - 世界から出た集約 (燃え尽きた灯など) のイベントも拾う。範囲が、外した集約を覚えておく
   - まとまりは、知覚の「1 つの確定の範囲から出た刺激は 1 人に 1 つ」の単位になる
5. `roll_back` は、トランザクションを巻き戻し、手元に持った集約を捨てる。イベントは返さない
6. `attempt_apart` は、手元の変化を DB に書き出し、それまでのイベントを集約から範囲に移してから `SAVEPOINT` を置く。手元の集約にしか変化が無いので、書き出さずに `SAVEPOINT` を置いても何も戻らない。work の中で世界が断った印 (`WorldRefusal`) のある例外が起きたら `ROLLBACK TO` して手元の集約を捨て (次に引くと `SAVEPOINT` の時点の行を読む)、断った理由を返す。印の無いドメイン例外と、ドメイン例外でない例外は、同じく巻き戻してから投げ直す。断りではなくコードや設計の誤りなので、断りとして記録しない。入れ子にしてよい

`SettleWorldConditions` は、出来事・反応の発火 1 回ごとに、`ForEveryoneEffect` は 1 人ごとに、小さな範囲を使う ([use_cases.md](use_cases.md))。範囲を 1 つの発火ごとに分けて確定すると、効果の中から 1 人ずつ確定できず、イベントのまとまりも分かれて途中でハンドラが走るので、そうしない。

## 書く時機を差し替えられるようにする

いまは、確定のたびに書く (write-through)。エージェントの行為は LLM が考えるので数秒に 1 回で、1 秒に数回の確定なら SQLite への書き込みは行為の時間に埋もれる。保存と読み込みが毎回の確定で通るので、書き忘れはその場で壊れて分かり、落ちても最後の確定まで戻るだけで済む。

遅いと測れたら、application を変えずに infrastructure の中で差し替える。差し替えの候補:

- 集約を範囲をまたいでメモリに持ち続け、書くのは確定のときだけにする (断られたら、手元の集約も確定前に戻す)
- 書き出しを 1 tick ごとにまとめる (落ちたら、その tick の分を失う)

差し替えられるように、application とドメインは次を守る。

- ドメインは `WorldFacts` / `WorldAggregates` だけを知り、範囲の始め方も保存されるかも知らない。application は `WorldStore` / `WorldSession` だけを知り、SQLite であることも、メモリに持つかどうかも知らない
- 集約を範囲の外へ持ち出さない。範囲が終わったら、引いた集約は使わない
- 小さな範囲 (`attempt_apart`) をまたいで集約の参照を持たない。小さな範囲が断られると、手元の集約は作り直される。小さな範囲の後は、集約を引き直す
- イベントは `commit` が返したものだけを配る。集約から直接取り出さない
- `WorldStore` の実装が守る約束 (範囲の中で書き換えたものがすぐ読める、断られたら何も残らない、世界から出た集約のイベントも返す、無い集約は作らない) は、実装に依らない共通のテストにまとめる。実装を差し替えたら、同じテストを通す

## 書き忘れを止める

- アーキテクチャのテストで、game_world のすべての集約と帳簿に、memento と JSON の変換が登録されていることを見張る。集約を足して保存を忘れると、テストが落ちる
- 集約ごとに、状態を変えたあと保存して読み戻すと、元と同じ memento になることを確かめる
- JSON にするときに知らない形の値が来たら止める (黙って捨てない)

## Being の記憶と遊びの進行

Being の記憶と遊びの進行 (配役 `Cast`、巡り `TurnRounds`) も、世界と同じ決まりで SQLite に置く。run を止めても、残った `OUT` を開き直して続きから回せるようにするため。決めた経緯は #2346。

### 置き場所

| 何を | ファイル | 理由 |
|---|---|---|
| 世界の状態 | `OUT/world.sqlite` | 上の節のとおり |
| 遊びの進行 (`Cast`、`TurnRounds`) | `OUT/world.sqlite` の表 `play_state` | 巡りは世界の tick と 1 対 1 に進む。同じファイルなら、巡りと世界を同じトランザクションで確定でき、ずれが生まれない |
| Being の記憶 | `OUT/beings.sqlite` | Being は環境 (世界) をまたいで生き続けるので、世界の DB に入れない |

遊びの進行の保存先は play_session の側に置き、世界の保存先と同じ接続を受け取る。play_session は game_world の infrastructure を import しない。

### Being の記憶の表

```sql
CREATE TABLE being_storage (               -- 1 行だけ
    storage_version INTEGER NOT NULL,      -- 表の形の版
    checkpoint TEXT                        -- 遊びの進行が書くチェックポイント。Being は中身を読まない
);

CREATE TABLE being_state (                 -- 集約。1 つを 1 行
    kind TEXT NOT NULL,                    -- "being"、"short_term_memory"、"episode" など
    being_id TEXT NOT NULL,                -- 持ち主の Being
    key TEXT NOT NULL,                     -- Being に 1 つの集約は being_id、エピソードは episode_id
    version INTEGER NOT NULL,              -- その kind の JSON の形の版
    state TEXT NOT NULL,                   -- memento を JSON にしたもの
    PRIMARY KEY (kind, being_id, key)
);
```

- 世界の `world_state` と違うのは `being_id` の列だけ。エピソードは 1 件ずつの集約なので、持ち主の Being で引く列が要る。JSON の中を SQL で検索しない決まりは同じ
- 1 行にする集約: `Being` (人柄と居場所)、`ShortTermMemory`、`Episode` (1 件ずつ)、`MemoBook`、`AcquaintanceRoster`、`VisitedPlaces`、`MemoryTurn`
- 記憶のターン数は、値 1 つの集約 `MemoryTurn` にする。読む側 (`MemoryTurnReader`) と進める側 (`MemoryTurnClock`) に分かれている形は保つ
- memento、`from_memento` がイベントを出さないこと、行の版が合わなければ止めることは、世界と同じ

### 共通の部品の置き場所

memento と JSON のあいだの変換の枠 (`AggregateCodec`、`StoredMemento`、`AggregateCodecs`、JSON の部品) は、ゲームにも Being にも属さないトップレベルのパッケージ `src/ai_rpg_world/persistence/` に置き、両方から使う。Being はゲームのパッケージを import しないため。集約ごとの codec は、それぞれの側に置く (`game_world/infrastructure/persistence/`、`being/infrastructure/persistence/`)。読み戻した memento から集約を作るときに集約が投げる例外は、側ごとに違う (`GameWorldDomainException`、`BeingDomainException`) ので、登録するときに `readable_errors` として渡し、壊れた行として扱わせる。

### application から見た形

```python
class BeingStore(Protocol):
    def add_being(self, being: Being) -> None: ...        # 初めて会う Being を一度だけ書く。すでにいれば断る
    def session(self) -> BeingSession: ...                # 1 つの確定の範囲を始める
    def mark_checkpoint(self, label: str) -> None: ...    # 遊びの進行が書くチェックポイント。Being は中身を読まない
    def checkpoint(self) -> str | None: ...

class BeingSession(Protocol):
    def beings(self) -> BeingRepository: ...
    def short_term_memories(self) -> ShortTermMemoryRepository: ...
    def episodes(self) -> EpisodeRepository: ...
    def memo_books(self) -> MemoBookRepository: ...
    def acquaintances(self) -> AcquaintanceRepository: ...
    def visited_places(self) -> VisitedPlacesRepository: ...
    def memory_turns(self) -> MemoryTurnClock: ...
    def commit(self) -> tuple[DomainEvent, ...]: ...      # 確定し、範囲の中で出たイベントを出た順に返す
    def roll_back(self) -> None: ...
```

- 範囲の中のリポジトリは、今の形 (`get` / `save`) のまま。`save` は範囲の手元に持つだけで、`commit` でまとめて書き出す。今はリポジトリが `save` のたびにイベントを配り手に渡しているが、それを `commit` のあとに移す。世界の `CommandScope` と同じく、確定したイベントだけを配る
- ユースケースは、世界の `CommandScope` と同じ形の `BeingScope` から範囲を受け取る。今コンストラクタで受けているリポジトリは、範囲から引く形に変える
- 範囲の外へ集約を持ち出さない、イベントは `commit` が返したものだけを配る、は世界と同じ

### 範囲の切り方

Being の記憶の 1 つの範囲は、1 つのユースケースの呼び出し。世界の範囲とは別のファイルの、別のトランザクションになる。

ゲンが金庫を開けるターンを例にする。全員が同時に考える進め方 (`BeingsTakingTurnsAtOnce`、run の既定) の順で、【】が 1 つのトランザクション。

| 順 | 何をするか | どこが | トランザクション |
|---|---|---|---|
| 1 | 全員について、場面・選べる候補・時刻を組み、見せた体の値を覚える | 世界 (`DescribeScene`、`OfferActionChoices`、`MarkBodyAsShown`) | 1 人ごとに【世界】。覚えるところだけ書く |
| 2 | 全員について、裏で書き終わったいきさつ・エピソードを記憶に入れてから、作業記憶を組んでプロンプトを作る | Being (`ChooseAction.prompt` の `take_in_finished`) | 書き起こし 1 件ごとに【Being】。プロンプトを組むのは読むだけ |
| 3 | 巡りに「全員が選び始めた」と書く | 遊びの進行 (`TurnRounds.begin_choosing`) | 【世界】 |
| 4 | 全員の LLM が並んで考える。ゲンの LLM は「金庫を開ける (番号 1907)」を返す | 裏のスレッド (`ChooseAction.think`) | どの DB にも触れない |
| 5 | 返ってきた人から順に、巡りに「選び終わった」と書く | 遊びの進行 (`finish_choosing`) | 【世界】 |
| 6 | メモを書き、短期記憶に 1 手を書き、記憶のターンを進め、訪れた場所を覚える | Being (`ChooseAction.settle`) | 【Being 1】途中で例外なら全部巻き戻す |
| 7 | 金庫を開ける。金庫の中身が出てくる | 世界 (`TakeChosenAction`) | 【世界】世界が断れば巻き戻す |
| 8 | ゲンの行動の結果と、そのとき届いた観測 (金庫が開いた、中に手紙がある) を短期記憶に書く | Being (`ReceiveActionTaken`) | 【Being 2】 |
| 9 | ゲンのターンを終える。短期記憶の範囲が埋まれば、裏の書き起こしを頼むイベントが出る | Being (`EndBeingTurn`) | 【Being 3】確定したあとに、イベントを裏のスレッドに渡す |
| 10 | 巡りに「ゲンのターンが終わった」と書く | 遊びの進行 (`finish_turn`) | 【世界】 |
| 11 | 全員のターンが終われば、巡りを閉じて世界の時間を進め、落ち着かせる | 遊びの進行 (`close_round`) と世界 (`AcceptWorldTimePassage`) | 【世界】1 つの範囲にする |
| 12 | Being の側に、閉じた巡りの数をチェックポイントとして書く | Being (`mark_checkpoint`) | 【Being】 |

- 1 人ずつ考える進め方 (`BeingsTakingTurnsOneByOne`) でも、1〜3 は同じく巡りの頭に全員ぶんを行う。4 から 10 を、渡された順に 1 人ずつ進める。トランザクションの切り方は同じ
- 思い出す・目次を直すを選んだターンは、6 で思い出す・目次を直すを書き、世界には渡さない。7 と 8 は起きない
- 6 を 1 つのトランザクションにすると、今のコードが順番で守っている「1 手を短期記憶に書いてから記憶のターンを進める」は、まとめて確定するので要らなくなる。訪れた場所だけ書けずに残る、という途中の状態も無くなる
- 11 で巡りを閉じること・時間を進めること・落ち着かせることを 1 つの範囲にするのは、巡りが世界の tick と 1 対 1 に進むため。別々の範囲だと、間で落ちると閉じた巡りの数と tick がずれ、時間は進んだのにその tick の出来事が起きていない世界も残る
  - 巡りを閉じる変更は、世界の範囲に「世界と一緒に確定する変更」(`ChangesCommittedWithTheWorld`) として渡す。世界はその中身を知らない
  - 確定の中で時間の経過の部分と落ち着かせの部分を区切り、部分ごとに配る。確定したイベントの区切り方 (D2206) は確定の中身で決まるので、混ぜると届き方が変わるため
  - 時間の経過の知らせは、落ち着かせ終えた世界を読んで作る (D2330)
- LLM を呼ぶのは 4 (`think`) と、裏のスレッドの書き起こしだけにする。範囲を開いたまま LLM を待たない
- 裏のスレッドは LLM を呼ぶだけで、記憶の読み書き (`prepare` と `apply`) は本線で行う。なので、Being の DB への接続は本線の 1 本で足りる。`prepare` は確定したイベントを配るときに動くので、それ自身の読む範囲を開く
- 環境に入る (`EnterEnvironment`)、離れる (`LeaveEnvironment` の書き起こしを記憶に入れるところ)、観測を受け取る (`PerceiveObservation`) も、それぞれ 1 つの範囲

世界と Being は別のトランザクションなので、巡りの途中で落ちると食い違いが残る。たとえば 6 と 7 のあいだで落ちると、Being は金庫を開ける 1 手を覚えているのに、世界では金庫が閉じたまま。8 の前で落ちると、世界では金庫が開いたのに、ゲンは知らない。食い違いは戻さず、巡りの途中で落ちた run は開き直さない (下の「開き直すときに確かめること」)。

### 止め方: 中断と終わり

| 止め方 | 何をするか | 開き直せるか |
|---|---|---|
| 中断 | 環境から離れずに止める。短期記憶は DB にそのまま残る | 開き直して続きから回せる |
| 終わり | 今と同じく、全員が環境から離れ、まだ書き起こしていない短期記憶をエピソードに書く。書いた出来事に印を付け、環境から外れる (#2296) | 世界が続いていれば開き直せる。開き直すときは、配役の全員を環境に入れ直してから続ける。世界が終わっていれば断る |

- 世界が終わった (結末が出た) ときは、終わり
- 選べない失敗が続いて止まったときは、中断。その巡りを閉じてから止めるので、提供元を替えて続きから回せる (design_decisions D2433)
- 支払いを理由に LLM の呼び出しを断られた (HTTP 402) ときは、中断。断られた人の手番を残し、巡りを開いたまま、時間を進めずに止める。続きは、開いている巡りの残りの手番から回す (design_decisions D2761)
- 巡りの上限で止まったとき (巡りの切れ目で止まる) にどちらにするかは、実験の設定 (profile) で決める。既定は今と同じ終わりなので、分析で見ている run の終わりの記憶は変わらない
- 中断するときも終わりのときも、裏の書き起こしを上限の時間まで待ち、書き終わった分を記憶に入れてから、止め方の印を書く (`MemoryWritingOnThreads.shutdown`)。書き起こしでこちらのコードの不具合が見つかれば、印を書かずに止まるので、その run は開き直せない (design_decisions D2563)。待ちきれなかった書き起こしがあったことは run_end に残す。範囲が埋まったことを知らせるイベントは一度しか出ないので、捨てた範囲のエピソードは開き直しても書かれない
- 遊びの進行の `play_state` に、止め方を残す。回っているあいだは「回っている」で、中断か終わりで止めたときに書き換える
  - 止め方は巡り (`TurnRounds`) が持つ。巡りを開けるのは回っているあいだだけ。続けられるのは止めた巡りだけで、終わりで止めた巡りが開いていれば断る。中断で開いている巡りは、開き直さずに残りの手番から続ける (`stop` / `resume` / `take_up_round`)
  - 巡りの上限で止まったときの止め方は、profile の `PLAY_STOP_AT_ROUND_LIMIT` (`"end"` が既定、`"interrupt"`) で選ぶ
  - 続けるときは、その run で回す巡りの数だけ上限を延ばす。失敗の連続で止めた巡りなら、失敗の数えも消す
- 止めるときに、世界の乱数の状態を `world` の表に残す。続きの run は、通しで回した run と同じ乱数の並びを引く。巡りの途中で落ちた run は開き直さないので、止めるときにだけ書けば足りる
- 離れるとき、短期記憶の出来事は残し、「ここまでエピソードに書いた」印を付ける。次に離れるときは印より後だけを書くので、終わりで止めた run を開き直して続けても、同じ出来事のエピソードは重ならない (#2296)

### 開き直すときに確かめること

続きから回す入口は `make experiment-resume-game-world ... RESUME_FROM=<前の OUT>`。前の OUT の 2 つのファイルを新しい OUT に写してから開くので、前の run の終わりの状態はそのまま残る。

- 乱数は前の run が止めたときの状態から続けるので、続きの run の profile の `SCENARIO_RANDOM_SEED` は使わない。run の始めにそう表示する
- 続きの run が途中で落ちると、写しは「回っている」のまま残り、もう開き直せない。前の OUT は変わらないので、そこからやり直す

どれかが合わなければ、読み捨てずに止める。止めたときの文に、どちらのファイルの何が違うかを出す。

- 両方のファイルの表の版が、今のコードと同じ
- 世界の DB の `world_id` と、遊びの進行の世界が同じ
- 配役 (`Cast`) の Being と、`beings.sqlite` の Being が同じ集まり (ID と名前)
- 遊びの進行の止め方が中断か終わり。「回っている」なら巡りの途中で落ちているので止める
- 世界がまだ終わっていない
- 終わりで止めた、開いたままの巡りが無い。D2433 より前の run は、失敗の連続で止まると巡りが開いたまま残っている。中断で開いたままの巡り (D2761) は続けられる
- 遊びの進行の「閉じた巡りの数」と、`beings.sqlite` のチェックポイントが同じ。違えば、巡りを閉じてからチェックポイントを書くまでのあいだで落ちている。止めたときの文に「world.sqlite は N 巡り、beings.sqlite は M 巡り」と出す。Being の側を戻す仕組みは作らない

チェックポイントは遊びの進行が書き、Being は中身を読まない。Being はゲームの巡りを知らないので、中身の分からない文字列として持つ。

### 書き忘れを止める

- アーキテクチャのテストで、`being/domain` のすべての集約に、memento と JSON の変換が登録されていることを見張る。play_session の集約 (`Cast`、`TurnRounds`) も同じ
- 集約ごとに、状態を変えたあと保存して読み戻すと、元と同じ memento になることを確かめる
- `BeingStore` の実装が守る約束 (範囲の中で書き換えたものがすぐ読める、断られたら何も残らない、`commit` がイベントを出た順に返す) は、実装に依らない共通のテストにまとめる
- 世界と同じく、メモリだけの実装は持たず、テストは SQLite のメモリ上の DB (`:memory:`) で回す。古い世界が使うメモリの実装は、古い世界を消す #2236 まで残す

### 記憶の読み方

run の分析は、コーディングエージェントが `sqlite3` で 2 つのファイルを読んで行う。書き出す入口は持たない。同じ中身の写しを持つと、保守するものが増えるため (#2321、#2322 と同じ判断)。

各集約の行の `state` の列は、memento を JSON にしたもの (codec の形) なので、`json_extract` と `json_each` で読める。下の例は `haru` を読む。別の人を読むときは `haru` を置き換える。

- 下の SQL は、テスト (`tests/docs/test_reading_memory_in_persistence_doc.py`) がこの節から読み出して、スタブの run の `OUT` に流す。SQL を直すときは、この節を直せばテストも追う
- 各ブロックの 1 行目のコメントに、読むファイルを書く。2 行目に `-- 空のこともある` と書いたブロックは、行が無くてもよい (スタブはメモを書かない)
- `json_extract` は、キーの名前を間違えても誤りにならず null を返す。テストは、どの列もまるごと null にならないことを見る。値が null になりうる欄は `json_type` で読む (無ければ null、JSON の null なら `'null'`)
- 空のこともあるブロック (メモ帳) は、スタブの run では行が無いので、キーの名前の間違いをテストで見つけられない。直すときは codec (`memo_book_codec.py`) のキーと突き合わせる

人と Being の対応 (配役) は `world.sqlite` にある。記憶は Being ごとなので、人の名前から読むときはここで Being の ID を引く。

**記憶のターン**は、Being が 1 手を選ぶたびに 1 進む数。環境を離れるとき、最後の 1 手のあとに観測が届いていれば、さらに 1 進む (#2296)。世界の tick や時刻とは別の数で、プロンプトには出ない。エピソードの `written_turn` や、短期記憶の各出来事の `turn` は、この数で書いてある。プロンプトの【直近の出来事】の「Day 1 深夜 0:30」に当たるのは、観測の時刻 (`observation.time.display`) のほう。

例の出力は `sqlite3 -header` (または `.headers on`) で列名を出したもの。スタブで 3 tick 回し、終わりで止めた run を読んだ。長い値は 40 文字で切って「…」を付け、改行は `\n` と書いた。

```sql
-- world.sqlite
select json_extract(m.value, '$.person') as person,
       json_extract(m.value, '$.being_id') as being_id,
       json_extract(m.value, '$.being_name') as being_name
from play_state, json_each(json_extract(state, '$.members')) as m
where kind = 'cast';
```

```
person|being_id|being_name
haru|haru|ハル
mio|mio|ミオ
gen|gen|ゲン
sayo|sayo|サヨ
```

ある Being の記憶の種類と件数:

```sql
-- beings.sqlite
select kind as memory_kind, count(*) as rows
from being_state where being_id = 'haru' group by kind order by kind;
```

```
memory_kind|rows
acquaintance_roster|1
being|1
episode|1
memory_turn|1
short_term_memory|1
visited_places|1
```

人柄と居場所 (環境にいなければ居場所の型は `'null'`、いれば `'object'` で、中身は `json_extract(state, '$.attachment')` で読む):

```sql
-- beings.sqlite
select json_extract(state, '$.persona.name') as name,
       json_extract(state, '$.persona.background') as background,
       json_type(state, '$.attachment') as attachment_type
from being_state where kind = 'being' and being_id = 'haru';
```

```
name|background|attachment_type
ハル|山の測量を請け負ってきた測量士。|null
```

記憶のターンと、短期記憶のうちエピソードに書いたターンの範囲 (どちらも記憶のターンの数。design_decisions D2417):

```sql
-- beings.sqlite
select json_extract(turn.state, '$.turn') as memory_turn,
       json_extract(short.state, '$.written_in_episodes') as written_in_episodes
from being_state as turn join being_state as short on short.being_id = turn.being_id
where turn.kind = 'memory_turn' and short.kind = 'short_term_memory' and turn.being_id = 'haru';
```

```
memory_turn|written_in_episodes
4|[{"first_turn":1,"until_turn":4}]
```

エピソード (書いた記憶のターン、目次、本文):

```sql
-- beings.sqlite
select json_extract(state, '$.written_turn') as written_at_memory_turn,
       json_extract(state, '$.index.summary') as summary,
       json_extract(state, '$.body') as body
from being_state where kind = 'episode' and being_id = 'haru'
order by json_extract(state, '$.written_turn');
```

```
written_at_memory_turn|summary|body
3|ハルの記憶 1|- [Day 1 深夜 0:00] [行動] あなたは言った: 「ふむ」\n  …
```

短期記憶の観測 (外から届いたもの):

短期記憶の出来事には、自分の行動 (`attempt`)、観測 (`perception`、外から届いたもの。自分の行動の行ではない)、1 手を出せなかったこと (`lapse`) の 3 種類が入る。下の SQL は観測だけを取り出す。自分の行動は `$.attempt.call_text` (選んだ呼び出し) と `$.attempt.turn` で読む。

```sql
-- beings.sqlite
select json_extract(e.value, '$.perception.turn') as memory_turn,
       json_extract(e.value, '$.perception.observation.time.display') as observed_at,
       json_extract(e.value, '$.perception.observation.body') as body
from being_state, json_each(json_extract(state, '$.experiences')) as e
where kind = 'short_term_memory' and being_id = 'haru' and json_extract(e.value, '$.perception') is not null;
```

```
memory_turn|observed_at|body
2|Day 1 深夜 0:00|ミオが「ふむ」と言った。
3|Day 1 深夜 0:30|ミオが「ふむ」と言った。
4|Day 1 深夜 1:00|ミオが「ふむ」と言った。
```

知り合いと、訪れた場所:

```sql
-- beings.sqlite
select json_extract(a.value, '$.name') as name,
       json_extract(a.value, '$.how_known') as how_known,
       json_extract(a.value, '$.met_count') as met_count
from being_state, json_each(json_extract(state, '$.acquaintances')) as a
where kind = 'acquaintance_roster' and being_id = 'haru';
```

```
name|how_known|met_count
ミオ|INTRODUCED|0
```

```sql
-- beings.sqlite
select json_extract(p.value, '$.environment_name') as environment_name,
       json_extract(p.value, '$.place') as place
from being_state, json_each(json_extract(state, '$.places')) as p
where kind = 'visited_places' and being_id = 'haru';
```

```
environment_name|place
廃坑の山村|北の竪坑口
```

メモ帳:

```sql
-- beings.sqlite
-- 空のこともある
select json_extract(m.value, '$.kind') as memo_kind,
       json_extract(m.value, '$.text') as text,
       json_extract(m.value, '$.written_turn') as written_at_memory_turn
from being_state, json_each(json_extract(state, '$.memos')) as m
where kind = 'memo_book' and being_id = 'haru';
```

スタブはメモを書かないので、例の出力は無い。

### 置き換わったもの

- run の終わりに書いていた `OUT/beings/<person_id>.json` (#2322) は、#2346 で消した。記憶は `beings.sqlite` を上の読み方で読む
- 新しい世界は `BeingMemorySnapshotService` を使わなくなった。古い世界の Snapshot そのものも #2668 で消した

### run_end に残すもの

- 開いた DB のファイル (`world.sqlite`、`beings.sqlite`)
- 続きから回したかどうかと、どの巡りから続けたか
- どちらの止め方 (中断 / 終わり) で止めたか

## この先

- 版から版への変換は、要るときに版ごとの関数として足す
