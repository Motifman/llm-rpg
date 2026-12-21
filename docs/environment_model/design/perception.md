# 知覚 (Stimulus と Perceived)

世界で起きたことを、誰が、どれだけはっきり知るか。決めた経緯は #1974。

```
確定したドメインイベント
  ↓ OccurrencesInCommit がまとまり (1 つの行為、1 回の発火、時の経過のイベント 1 つ) に分ける
  ↓ StimulusTranslator が刺激に変える
刺激 (Stimulus)
  ↓ DeliverPerception が知覚しうる人を選び、材料を集めて、刺激に聞く
知覚の結果 (Perceived / NotPerceived / NoticedLater)。まとまりごとに、届けた記録 (PerceptionDeliveryReport) も作る
  ↓ 観測の出口が時刻の札 (何日目と時:分。D2222) を付ける
Being の契約の観測 (文は TextWithAssignedPeople のまま。人のプレースホルダーは Being が埋める)
```

確定したイベントは、まとまりに分けて刺激に変える (D2206)。

- 行為と、作者の出来事・反応の発火は、1 回ずつを 1 まとまりにする。確定したイベントを出た順 (`DomainEvent.sequence`) に読み、行為と発火の記録のイベント (`PersonActedEvent`、`ActionAttemptFailedEvent`、`HappeningFiredEvent`、`ReactionFiredEvent`) までを 1 まとまりにする。効果は記録より先に当たるので、その発火の効果から出たイベントは、その発火のまとまりに入る。最後の記録より後に出たイベント (世界の終わりなど) は、最後のまとまりに入る
- 時間を進めた部分 (`WorldTickAdvancedEvent` を含む) では、イベント 1 つずつを 1 まとまりにする。時計が進んだあとの落ち着かせは、確定は同じでも別に配られるので (`session.end_part`)、上の発火の決まりに従う。同じ tick に広場へ着いたハルとゲンは、広場のサヨにどちらも届く
- どちらでもない確定 (ハンドラの確定など) は、確定全体で 1 まとまり。原因は名前の無い原因 (`UnnamedCause`) で、イベントの種類名を並べる

1 つのまとまりから出た刺激は、1 人には、知覚できたもののうちいちばん多くを伝えるもの 1 つだけを渡す (D2268-20)。扉が開くのを見た人に、同じ扉の音を別の観測として重ねないため。伝える量は「言葉」(何が言われたか) と「出来事」(何が起きたか) の 2 段階で、言葉まで伝えるのは声 (`Voice`) をはっきり聞いたときだけ。伝える量が同じなら、下の聞く順で先のものを渡す。後ろの刺激は、すでに渡すと決めたものより多くを伝えうるときだけ試す。差し替えた刺激は、受け取る人の観測の順で、差し替えられた刺激の位置に入る。数えるのは、同じものを別の感覚で知る刺激 (本人の体・見える・聞こえる) だけで、世界の知らせ (結末、時間帯、作者の `announcement_to`) は数えず、ほかと重なっても届ける。世界の知らせは見聞きしたことの言い換えではなく、別のことを伝えるため (D2203)。聞く順は、起きたことの種類 (`StimulusKindInDeliveryOrder`) の順 (D2553)。行為・失敗・作者の出来事の文が最初で、着いた、獣が逃げた・死んだ、人が倒れた・死んだ、各種の知らせと続く。種類が同じなら 本人の体 → 見える → 聞こえる → 世界の知らせ、感覚も同じなら目立つ刺激 (`Notable`) を目立たない刺激 (`Background`) より先にし、それも同じならイベントの通し番号の順 (出た順) にする。違う種類の刺激どうしでは、イベントの出た順を入れ替えても届くものは変わらない。数える刺激のうち、決まった種類の見える刺激 (倒れたこと、その場で死んだこと、獣の死んだ・逃げた文、瞬間移動の着いたところの見え方) と、状態にかかった・状態が終わった本人の体の刺激 (D2014、D2014-2) (`is_perceived_even_with_others`) だけは、ほかと重なっても届ける。

知覚の決まりはドメインサービスにしない。規則は知覚する人 (`Perceiver`) と刺激、明るさと音の値に置き、世界を何でも読める窓口 (`WorldFacts`) は渡さない。

## 人と文

```python
@final
@dataclass(frozen=True)
class PersonHandle:                       # 環境の中で 1 人をずっと指す印。名前ではない
    value: int                            # 0 以上

@final
@dataclass(frozen=True)
class PersonRef:
    handle: PersonHandle
    appearance: DescriptionText           # CharacterDeclaration.appearance
    visible_name: DisplayName | NoVisibleName   # 名札の世界 (WorldRules.name_tags) か、見る人が名前を知っている相手 (NamesKnownByPerson) だけ

@final
@dataclass(frozen=True)
class Unidentified: ...                   # 見分けのつかない人。印を持たない

@final
@dataclass(frozen=True)
class ViewerInText: ...                   # 文の中に出てくる、その文を見る本人。印を持たない。Being が「あなた」と呼ぶ (D2584)

PersonAssignedInText = PersonRef | ViewerInText | Unidentified

@final
@dataclass(frozen=True)
class TextWithAssignedPeople:
    template: str                         # プレースホルダーは人だけ ({actor} {target})
    people: Mapping[str, PersonAssignedInText]   # 文のプレースホルダーと鍵が過不足なく揃う。揃わなければ断る

@final
@dataclass(frozen=True)
class TextWithUnassignedPeople:       # 作者が宣言に書く、人がまだ決まっていない文
    template: str

    def placeholders(self) -> frozenset[str]: ...
    def about(self, people: Mapping[str, PersonId]) -> TextAboutPeople: ...
    def assign(self, people: Mapping[str, PersonAssignedInText]) -> TextWithAssignedPeople: ...

@final
@dataclass(frozen=True)
class TextAboutPeople:                    # プレースホルダーに、誰のことかだけを当てた文。誰が見るかはまだ決まっていない
    template: TextWithUnassignedPeople
    people: Mapping[str, PersonId]        # 文のプレースホルダーと鍵が過不足なく揃う。揃わなければ断る

    def seen_by(self, view: PeopleAsSeen) -> TextWithAssignedPeople: ...   # 見る人から見た呼び方を当てる。人ごとに view.in_text を使う
    def unidentified(self) -> TextWithAssignedPeople: ...                  # 誰も見分けられない (暗がり、誰の声か分からない)

class PeopleAsSeen(Protocol):             # 1 人の見る人から見た、人の呼び方。知覚を届けるところ、いまできることを組むところが作る
    def ref_of(self, person: PersonId) -> PersonRef: ...                    # 選ぶ候補、照合、名前を知っているかに使う。見る人自身も PersonRef
    def in_text(self, person: PersonId) -> PersonRef | ViewerInText: ...    # 文に当てるときに使う。見る人自身なら ViewerInText

@final
@dataclass(frozen=True)
class PeopleSeenBy:                       # PeopleAsSeen の実装
    viewer: PersonId
    register: PeopleRegisterReading       # 番号、名前、見た目 (world_state.md の PeopleRegister)
    name_tags: bool                       # WorldRules.name_tags
    names_known: NamesKnownReading        # 見る人が名前を知っている相手 (NamesKnownByPerson。始まりは CharacterDeclaration.knows_at_start、#2384)

    def ref_of(self, person: PersonId) -> PersonRef: ...
        # 名前を出すのは、名札の世界か、名前を知っている相手か、見る人自身
        # 名前を出す相手の名前が名簿に記録されていなければ、見た目だけに落とさず断る (PeopleRegister.name_of)
```

ゲームが作る文には、ほかの人の名前を文字として入れず、必ず `PersonRef` で渡す。列挙の値やキーもそのまま入れず、宣言の呼び名を使う。

- 型の名前の Person は 1 人 (`PersonHandle`、`PersonRef`)、People は文の中の人たちを指す。2 つの文の型はどちらもプレースホルダーを持ち、違いは誰が入るかが決まっているかだけ
- 文は 3 段で決まる。作者が宣言に書く文は `TextWithUnassignedPeople` ([world_design.md](world_design.md)、[condition.md](condition.md) の `failure_text`)。刺激を作るとき、条件を評価するときに、誰のことかが決まって `TextAboutPeople` になる。見る人が決まったところ (知覚を届けるところ、いまできることを組むところ、断られた本人に届けるところ) で、その人から見た呼び方を当てて `TextWithAssignedPeople` にする
- 同じ出来事や理由を、行った人と見ていた人が別の呼び方で見るので、見る人が決まる前に `PersonRef` を当てない。刺激と断られた理由は `TextAboutPeople` で持ち、知覚の結果 (`Perceived`) から先は `TextWithAssignedPeople`。プレースホルダーが埋まらないままの文は Being に渡らない
- プレースホルダーは人だけ。物や操作の名前は、宣言がどの物体・操作のものか分かっているので、作者が文に直接書く。例外は組み込みの行為の知覚の文 (`BuiltInActionPerceptions`、[world_design.md](world_design.md)) で、扱う物や場所が行為ごとに変わるので呼び名のプレースホルダーを書ける。刺激に変える役が先に呼び名で埋める
- プレースホルダーの書き方は `{名前}` だけ。名前は識別子に限り、位置のプレースホルダー (`{}` `{0}`)、変換 (`{actor!r}`)、書式指定 (`{actor:>3}`)、属性や添字 (`{actor.name}`) と閉じていない括弧は、作るときに断る。`{{` `}}` は文字の括弧

## 刺激

```python
Stimulus = SightStimulus | SoundStimulus | BodilyStimulus | AnnouncementStimulus

Salience = Notable | Background

@final
@dataclass(frozen=True)
class SightTexts:
    clear: TextAboutPeople
    dim: TextAboutPeople | NotSeenInDim                    # 暗くて人の見分けがつかないとき
    unseen_actor: TextAboutPeople | NotSeenWithoutActor    # 行った人が見えないとき (去った人の行為)
    noticed_later: TextAboutPeople | NotNoticedLater       # 倒れていた本人が起きてから気づくとき

@final
@dataclass(frozen=True)
class SightTarget:                        # 行為の相手と、相手が見る文。相手が involved に無ければ刺激を作れない
    person: PersonId
    texts: SightTexts

@final
@dataclass(frozen=True)
class SightStimulus:
    where: SpotId
    witness: SightTexts
    target: SightTarget | NoTarget
    seen_in_dark: bool                    # 暗くても見える行為か (光る物、大きな動き)。真なら真っ暗でも dim の文が届く
    actor_departed: bool                  # 行った人が去った人。生きている人には unseen_actor の文を届け、去った人には clear の文を届ける
    involved: tuple[PersonId, ...]
    salience: Salience
    kind: StimulusKindInDeliveryOrder     # 起きたことの種類。届ける順と、ほかと重なっても届けるかが決まる (D2553)。殴りかかった文を見ても、倒れたことは別に知る
    at: WorldTick
    present: WhoeverIsThere | PeopleWhoWereThere   # 作者の場所の知らせと行為の知らせは効果の前の、体の変化と獣の知らせは起きたときの居場所に置き直して聞く (D2207、D2216、D2583)

    def perceived_by(self, perceiver: Perceiver, lighting: Lighting, view: PeopleAsSeen) -> PerceptionOutcome: ...

@final
@dataclass(frozen=True)
class SoundStimulus:
    origin: SpotId
    loudness: Loudness                    # ささやき / ふつう / 大きい / とても大きい
    clear: TextAboutPeople
    muffled: TextAboutPeople               # 誰の声か分からない。くぐもる・かすかなときに unidentified() で当てる
    noticed_later: TextAboutPeople | NotNoticedLater
    source: Voice | Noise
    involved: tuple[PersonId, ...]
    salience: Salience
    kind: StimulusKindInDeliveryOrder
    at: WorldTick
    present: WhoeverIsThere | PeopleWhoWereThere

    def perceived_by(self, perceiver: Perceiver, reach: SoundReach, values: HearingValues, view: PeopleAsSeen) -> PerceptionOutcome: ...

@final
@dataclass(frozen=True)
class Voice:                              # 話す声。はっきり聞こえたときだけ、clear の文に見る人から見た呼び方を当てる
    whispered_to: PersonId | NotWhispered
    introduction: Introduction | NotIntroducing   # 名乗りの声。はっきり聞こえて話し手が見えている人が名前を知る (D2384)

@final
@dataclass(frozen=True)
class Noise: ...                          # 物音。はっきり聞こえても clear の文は unidentified() で当てる

@final
@dataclass(frozen=True)
class BodilyStimulus:                     # 行った本人の結果もこれ。暗くても自分のしたことは分かる
    person: PersonId
    text: TextAboutPeople
    salience: Salience
    kind: StimulusKindInDeliveryOrder
    at: WorldTick
    reaches_the_dead: bool = False        # 自分が死んだことだけ真

    def perceived_by(self, perceiver: Perceiver, view: PeopleAsSeen) -> PerceptionOutcome: ...

@final
@dataclass(frozen=True)
class AnnouncementStimulus:
    audience: frozenset[PersonId]         # 刺激に変える役が PeopleSelection で選んでおく。知覚の規則には facts を渡さないため
    text: TextAboutPeople
    salience: Salience
    kind: StimulusKindInDeliveryOrder
    at: WorldTick
    reaches_who_left_the_world: bool = False   # 結末の知らせだけが真。世界から外れた人には、これが真の知らせだけが届く
    kept_while_fainted: bool = True            # 時間帯の知らせだけが偽。倒れている相手には届けず、ためもしない

    def perceived_by(self, perceiver: Perceiver, view: PeopleAsSeen) -> PerceptionOutcome: ...
```

## 知覚する人

```python
Perceiver = LivingPerceiver | DepartedPerceiver | DeadPerceiver | PersonWhoLeftTheWorld | PersonGoneFromThePlace

@final
@dataclass(frozen=True)
class LivingPerceiver:
    person: PersonId
    life: Alive | Down
    location: Location
    attentive: bool                       # 耳を澄ましている

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness: ...

@final
@dataclass(frozen=True)
class DepartedPerceiver:                  # 死んで、去った人として動く人 (DepartedPerson)
    person: PersonId
    location: Location

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness: ...

@final
@dataclass(frozen=True)
class DeadPerceiver:                      # 死んで、去った人としても動かない人
    person: PersonId

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness: ...   # いつも Unaware

@final
@dataclass(frozen=True)
class PersonWhoLeftTheWorld:              # 作者の結末が決まって、世界から外れた人。居場所が無い
    person: PersonId
    life: Alive | Down

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness: ...   # LivingPerceiver と同じく、倒れていれば AwareOnWaking

@final
@dataclass(frozen=True)
class PersonGoneFromThePlace:             # 出来事・行為の効果の前にその場にいて、効果で死んだ・外れた人 (D2207、D2216)
    person: PersonId
    location: Location                    # 効果の前の居場所
    gone_because: NotPerceivedReason      # DEAD / LEFT_THE_WORLD

    def notices_surroundings(self, involved: bool) -> SurroundingsAwareness: ...   # いつも Unaware(gone_because)

SurroundingsAwareness = Aware | AwareOnWaking | Unaware
```

死んだ人が去った人として行為をしない世界 (`departed_persons_act` が偽) の死んだ人は `DeadPerceiver` になり、自分が死んだこと (`BodilyStimulus.on_dying`) のほかは何も知覚しない。どの場所にもおらず、周りに気づかないので、ほかの刺激は `NotPerceived` になり、見渡しても `NothingInView`。

| 刺激 | `LivingPerceiver` (`Alive`) | `LivingPerceiver` (`Down`) | `DepartedPerceiver` | `DeadPerceiver` | `PersonWhoLeftTheWorld` |
|---|---|---|---|---|---|
| 見える | 明るさで決まる | 自分が関わるものは `NoticedLater`、ほかは `NotPerceived` | 見える | `NotPerceived` | `NotPerceived` |
| 聞こえる | 音の届き方で決まる | 同上 | 聞こえる | `NotPerceived` | `NotPerceived` |
| 本人の体 | 感じる | 感じる (気を失っていても痛みや寒さは体に残る。#1974 の 6.) | 体が無いので、自分が死んだこと (`reaches_the_dead`) だけ感じる | 同左 | `NotPerceived` |
| 世界の知らせ | 届く | `NoticedLater` (知らせの文をそのままためる)。時間帯の知らせは、倒れている人を相手から外すので届かない | 届く | `NotPerceived` | 結末の知らせ (`reaches_who_left_the_world`) だけ届く。倒れていれば `NoticedLater` |

- 去った人は、同じ場所の見える刺激を、明るさに関わらず `SeesClearly` で clear の文で見る。音は、その場所に届いていれば `HearsClearly` で聞く。ただし宛先でないささやきは、生きている人と同じくかすか。去った人も行為ができるので、生きている人どうしの秘密が筒抜けにならないようにする
- 倒れている人は、見える刺激なら同じ場所にいること、音なら届くことだけで `NoticedLater` を受ける。明るさは見ない。文は、相手なら `target` の、ほかは `witness` の `noticed_later` で、`NotNoticedLater` なら `NotPerceived`
- 去った人の行為を生きている人が見るときは、明るさの規則はふだんどおりで、文は `unseen_actor`。`SeesShapes` なら `unidentified()` で当てる
- 誰にも見えない操作 (`witness: unseen`、`PerceptionDeclaration.witness` が `SeenByNoOne`) は、見える刺激 (`SightStimulus`) を作らない。同じ場所の生きている人にも、去った人にも、倒れている人 (起きてから気づく `noticed_later`) にも、操作したところは届かない。書いた音 (`SoundStimulus`) は今どおり作って届け、効果が起こした出来事・反応の知らせも今どおり届く。本人には成功の文が行為の結末として返る (D2486)
- 人が倒れたこと (`PersonFellEvent`) は、倒れた人の体のある場所の見える刺激として、共通の文 `person_perceptions.fell` (`PersonPerceptions`) で届ける。倒れ方 (獣、人の行為、飢え、仕掛け) では分けない。明るさ・去った人・倒れている人の扱いはふつうの目撃と同じで、明るければ「{actor}が倒れ、動かなくなった。」、暗ければ「暗がりで、誰かが倒れた。」、真っ暗なら届かない。殴った・刺した本人にも届く。倒れた本人と、ほかに倒れている人には届かず、ためもしない (`withheld_from`、起きてから知る文が無い)。体がどの場所にも無ければ作らない。殴る・刺す行為では作者の目撃の文と同じまとまりになるので、`always_delivered` で重ねて届け、作者の文の後ろに並ぶ。獣の攻撃と飢えは時間の経過のまとまりなので、もともと別のまとまりになる (D2547)
- 倒れた人が猶予を使い切って死んだこと (`PersonDiedEvent`) は、死んだ人の体のある場所の見える刺激として、共通の文 `person_perceptions.died` (`PersonPerceptions`) で届ける。明るさ・去った人・倒れている人の扱いはふつうの目撃と同じで、明るければ「倒れていた{actor}が、息を引き取った。」、暗ければ「暗がりで、倒れていた人影が息をしなくなった。」、真っ暗なら届かない。倒れている人には起きてから知る文が無いので届かず、ためもしない。死んだ本人には、去った人として同じ場所にいても渡さない (`withheld_from`)。本人には次の項の文が届く。体がどの場所にも無ければ作らない。死は時間の経過のまとまりで起きるので、倒した行為の目撃の文とは別のまとまりになり、重ねて届く (D2542)
- 人が倒れる間も無くその場で死んだこと (効果 `kill`、`PersonDiedEvent` の `how` が `DiedOnTheSpot`) は、共通の文 `person_perceptions.died_on_the_spot` で届ける。明るければ「{actor}が倒れ、そのまま息絶えた。」、暗ければ「暗がりで、誰かが倒れ、息をしなくなった。」。誰に届くかは倒れてから死んだ文と同じで、死んだ本人には渡さない。本人には次の項の文が届く。殺した行為と同じまとまりになるので、倒れた文と同じく `always_delivered` で作者の目撃の文に重ねて届ける。倒れた文 (`fell`) は出ない (D2556)
- 死んだ本人には、死んだこと (`PersonDiedEvent`) を本人の体の刺激 (`BodilyStimulus.on_dying`) で 1 回だけ届ける。その場で死んだら `person_perceptions.own_death_on_the_spot`「あなたはその場で息絶えた。」、倒れてから死んだら `own_death_after_falling`「あなたは倒れて動けないまま、息を引き取った。」。誰に、何でやられたかは言わず、文に人の名前は書けない。明るさ、体の居場所、`departed_persons_act` によらず届き、`always_delivered` で作者の相手の文の後ろに並ぶ (D2699-2)
- 移動の途中で倒れた・その場で死んだときは、共通の文 `person_perceptions.fell_on_the_way`・`died_on_the_way` を使い、「「{destination}」へ向かう途中の{actor}が倒れ、動かなくなった。」と道のりの行き先を言う。暗ければ、誰かも行き先も言わない。届くのは、体が横たわる区間の出発点にいる人 (D2687、D2583)
- 倒れた・死んだこと、獣が死んだ・逃げた・襲ったことは、イベントが持つ起きた場所と居合わせた人 (`WhereItHappened`) で届ける。同じ確定で体や見ていた人が移されても、起きた場所にいた人に届く (D2583)

移動中の人はどの場所にもいない。見える刺激には気づかず、区間の両端の場所で起きた「大きい」「とても大きい」音だけを隣の場所の音として聞く。聞こえ方は、その音の大きさを `loss_per_passage` 1 つぶん弱めて決める。

作者が書く結末と時間帯の知らせは、どちらも世界の知らせ (`AnnouncementStimulus`) にする (D2203)。

知覚の宣言 (`PerceptionDeclaration`) は知らせの欄を持たず、世界の知らせを作らない。シナリオが知覚に `announcement` を書けば、`null` でも読み込みで止める (D2495、D2497)。操作の結果の知らせは出来事・反応の `notice` (`announcement_to`) で書く。

| 知らせ | 元のイベント | 相手 (`audience`) | 目立ち方 | 倒れている人 |
|---|---|---|---|---|
| 結末 (`OutcomeDeclaration.announcement`) | `PersonOutcomeDecidedEvent` | 結末が決まった本人だけ。世界から外れていても届ける (居場所を問わない)。文の `{each_person}` も本人。死んだ結末 (`Died`) には出さない | `Notable` | `NoticedLater` でためて、目が覚めたとき、または気を失ったまま世界から外れるときに、たまった知らせと同じ順で届く |
| 店の売り買いと、店の品が傷んだこと (`ShopTexts.sold_notice` / `bought_notice` / `ran_out_notice`、D2224) | `ShopSoldItemsEvent` / `ShopBoughtItemsEvent` / `ShopItemsRanOutEvent` | 人の店の持ち主だけ。居場所を問わず、留守でも届く。作者の店では作らない | `Background` | `NoticedLater` でためて、目が覚めたときに届く。世界から外れた持ち主には届けない |
| 時間帯 (`DayPhaseDeclaration.announcement`) | `TimeOfDayChangedEvent` | 宣言の `audience` で選んだ人。`EveryoneAwake` なら起きている全員で、死んで去った人として動く人と移動中の人を含む。どちらでも倒れている人と、結末が決まって世界から外れた人は外す。`StimulusTranslator` が、その tick を進め終えた世界から選ぶ (D2330) | `Background` | 相手に入れないので、届かず、ためもしない |
| 効果 `announce` の知らせ (`AnnounceEffect`) | `AnnouncementMadeEvent` | 効果を当てた時点の世界で、`audience` で選んだ人。居場所を問わない。投票の始まりもこれで書く (D2636) | `Notable` | `NoticedLater` でためて、目が覚めたときに届く |
| 投票の結果 (`GroupDecisionRulesDeclaration` の `decided_announcement` / `undecided_announcement`) | `GroupDecisionReachedEvent` / `GroupDecisionUnresolvedEvent` | 世界にいる全員 (`WorldFacts.people`)。死んで去った人として動く人を含み、結末が決まって世界から外れた人は外す。(D2503) | `Notable` | `NoticedLater` でためて、目が覚めたときに届く |
| 票を入れたときの残りの人数 (`GroupDecisionTexts.ballot_cast`) | `BallotCastEvent` | 入れた人を除く、投票する人。最後の 1 票では作らない (D2503) | `Background` | `NoticedLater` でためて、目が覚めたときに届く |
| 候補が外れて票が戻ったこと (`GroupDecisionTexts.choice_withdrawn`) | `ChoiceWithdrawnEvent` | 外れた候補に入れていて、票が戻った人 (`returned_to`) だけ。同じ時間の経過で投票から外れる人は含めない。誰も入れていなければ作らない (D2528) | `Notable` | 相手に入らない (倒れた人は投票する人から外れている) |

- 例: 籠が上がってハルとサヨが外へ出たとき、坑道の奥のゲンには「ゲンは坑道に取り残された」だけが届き、ハルの結末は届かない。籠が上がる様子は、作者が出来事の知らせに書いて周りに伝える。結末の知らせは数えないので、同じ発火の籠の音を聞いたゲンにも両方届く
- 時間帯が変わって明るさも変わったときは、明るさの知らせ (`DeliverDarkeningHandler`、`DeliverSurroundingsOnBrighteningHandler`) と作者の時間帯の文の両方が届く。作者の文が明るさに触れるとは限らないため。重なりが気になれば、作者が文を直す
- 時間帯の知らせをためないのは、目が覚めたときに何時間も前の「夜になった」が届くと、いまの時刻と食い違うため。目が覚めたときの場面で分かれば足りる
- 気を失ったまま結末が決まった人は、世界から外れて目覚めない。外れるときに、たまった知らせ (結末の知らせを含む) を、目が覚めたときと同じくためた順で渡す。結末が後で必ず本人に届くようにするため
- 屋外の場所にいる人に限るときは、屋外の場所を並べて選ぶ (`is_at_spot` の `any_of`)。移動中の人はどの場所にもいないので選ばれない
- 例: トムが坑道にいるあいだにレナがパンを 3 つ買うと、トムに「店でパンが3つ売れ、30Gが入った。」が届く。誰が買ったかは書かない。トムがその場にいて見ていても、買う行為の目撃 (「レナが店でパンを3つ買った。」) と重ねて届ける。知らせは代金という別のことを伝えるので、結末の知らせと同じく数えない (D2224)
- 持ち主が世界から外れたあとに起きた売り買いと傷みは、知らせを作らない。倒れているあいだにためた店の知らせは、ほかのためた知らせと同じく、気を失ったまま外れるときに渡す
- 店の品が傷んだことは、地面の品物と違い、その場の人には届けない。場面の在庫の数が減って分かる。持ち主には留守でも届く (D2224)
- 店の知らせを目立たない知らせにするのは、売れるたびに持ち主の手番を考え直させないため
- 本人の体の刺激 (`BodilyStimulus`) にしないのは、倒れていても届いてしまい、結末を目が覚めたときに届ける決まりと食い違うため

## 知覚の結果

```python
PerceptionOutcome = Perceived | NotPerceived | NoticedLater

PerceivedQuality = SeesClearly | SeesShapes | HearsClearly | HearsMuffled | HearsFaintly | Felt | Told | NoticedOnWaking   # SightQuality と HearingQuality の値をそのまま使う。NoticedOnWaking は倒れている間にたまった知らせ (#2154)

@final
@dataclass(frozen=True)
class Perceived:
    perceiver: PersonId
    text: TextWithAssignedPeople
    quality: PerceivedQuality
    happened_at: WorldTick
    calls_attention: bool                 # 関わっている、または目立つ刺激をかすか以外で知覚した。本人の体と世界の知らせは目立つときだけ。世界は手番を起こさない。外側が考え直す目安に使う

@final
@dataclass(frozen=True)
class NotPerceived:
    reason: NotPerceivedReason

@final
@dataclass(frozen=True)
class NoticedLater:
    notice: MissedNotice
```

知覚しなかった刺激は、理由 (`NotPerceivedReason`) を持つ (D2206)。理由は刺激と知覚する人が決める。死んだ人 (`DeadPerceiver`) と世界から外れた人は居場所が無いので、見える・聞こえる刺激では「その場にいない」、他人の体の刺激では「本人の体ではない」になる。「死んでいる」「世界から外れた」になるのは、宛先に入っていた知らせが届かなかったときと、出来事・行為の効果で死んだ・外れた人に、その出来事の場所の知らせ・その行為の知らせが届かなかったとき (D2207、D2216)。

| 理由 | いつ |
|---|---|
| `ELSEWHERE` その場にいない | 見える刺激の場所にいない。作者の場所の知らせと行為の知らせでは、効果の前にその場所にいなかった (D2207、D2216)。効果の前から居場所の無い人 (死んだ人、世界から外れた人) の見える・聞こえる刺激 |
| `OUT_OF_EARSHOT` 遠い | 音が届かない。ささやきで鳴った場所にいない |
| `TOO_QUIET` 音が小さい | 届いたが、聞こえる大きさに足りない |
| `TOO_DARK` 暗くて見えない | 暗い・真っ暗で、その明るさの文が無い |
| `ACTOR_UNSEEN` 行為者が見えない | 去った人の行為で、行為者が見えないときの文が無い |
| `UNCONSCIOUS` 気を失っている | 倒れていて関わっていない。関わっていても、起きてから知る文が無い |
| `NOT_OWN_BODY` 本人の体ではない | 本人の体の刺激で、本人でない。体の無い去った人 |
| `NOT_ADDRESSED` 知らせの宛先でない | 世界の知らせの相手でない |
| `LEFT_THE_WORLD` 世界から外れた | 結末が決まって世界から外れた人が、宛先に入っていた知らせを受けない。出来事・行為の効果で外れた人が、その出来事の場所の知らせ・その行為の知らせを受けない (D2207、D2216) |
| `DEAD` 死んでいる | 去った人として行為をしない世界の死んだ人が、宛先に入っていた知らせを受けない。出来事の効果で死んだ人が、その出来事の場所の知らせを受けない (D2207) |
| `ALREADY_PERCEIVED` 同じものをもう知った | 同じまとまりの、同じかより多くを伝える別の感覚の刺激で、もう知った (1 人に 1 つ、D2268-20) |

## 届けた記録

`DeliverPerception` は 1 まとまりを届けるたびに、記録 (`PerceptionDeliveryReport`) を作って受け口 (`PerceptionReportReceiver`) に渡す (D2206)。`trace.jsonl` への書き出しは、run の入口を作るときに足す。

```python
@final
@dataclass(frozen=True)
class PerceptionDeliveryReport:
    cause: PerceptionCause                # ActionTaken | ActionFailed | HappeningFiring | ReactionFiring | TimePassed | Waking | UnnamedCause
    at: WorldTick                         # 届けた時刻
    stimuli: tuple[StimulusDeliveryResult, ...]   # 届けた順

@final
@dataclass(frozen=True)
class StimulusDeliveryResult:
    stimulus: StimulusDescription         # 種類 (Sense)、文 (はっきり知ったときの文の型)、場所、宛先
    perceived_by: tuple[PersonId, ...]    # 届いた
    kept_for: tuple[PersonId, ...]        # 起きてから知る形でためた
    missed_by: Mapping[PersonId, NotPerceivedReason]   # 届く見込みがあって届かなかった人と理由
```

- 届く見込みの無かった人 (`ELSEWHERE`、`NOT_OWN_BODY`、`NOT_ADDRESSED`) は、`missed_by` に残さない。刺激ごとに世界の全員が並ぶと、追いたい人が埋もれるため。どの理由を外すかは記録を作る側 (`PeopleReachedByStimuli`) が決める
- 居場所の無い人 (死んだ人、世界から外れた人) は、見える・聞こえる・他人の体の刺激では届く見込みが無かったので並ばない。外れたハルは扉の音の記録に並ばない
- 例: 広場でハルが扉を壊すと、記録には、見える刺激がハルとサヨに届き、音が広間のゲンに届き、坑道の奥のアキには音が「遠い」で届かず、サヨには音が「同じものをもう知った」で届かなかったことが残る

## 明るさ

```python
@final
@dataclass(frozen=True)
class LightingConditions:                 # 1 つの場所の明るさを決める材料。ユースケースが集める
    declared: Lighting                    # 場所の宣言 (雰囲気が変わっていれば、変わった値)
    outdoor: bool                         # SpotAtmosphere.outdoor
    dark_time_of_day: bool                # DayPhaseDeclaration.dark
    weather_obscures: bool                # WeatherDeclaration.obscures_sight
    light_source_present: bool            # その場所の誰かが、灯った光源を手に持っているか (荷の中では照らさない)

    def lighting(self) -> Lighting: ...
        # 宣言 → 屋外の場所なら、夜などの暗い時間帯 (DayPhaseDeclaration.dark) か、霧や嵐など見通しの悪い天候 (WeatherDeclaration.obscures_sight) のときに 1 段暗く。両方が重なっても 1 段だけ。屋内は変わらない
        # → 光源があれば、暗い・真っ暗を薄暗いへ

class Lighting(Enum):
    BRIGHT = "BRIGHT"
    DUSKY = "DUSKY"
    DARK = "DARK"
    PITCH_DARK = "PITCH_DARK"

    def sight(self) -> SightQuality: ...
    def sight_from_next_spot(self) -> SightQuality: ...   # 見通せる通路の向こうの場所 (隣) を見るとき。同じ場所より 1 段見えにくい (#2040)

SightQuality = SeesClearly | SeesShapes | SeesNothing
```

| 明るさ | 見え方 | 物体 | 人 | 隣から見たとき (`sight_from_next_spot`) |
|---|---|---|---|---|
| 明るい | `SeesClearly` | 見える | 見分けられる | `SeesClearly`。人を見分けられる |
| 薄暗い | `SeesClearly` | 見える | 見分けられる | `SeesShapes`。人影の数だけ |
| 暗い | `SeesShapes` | 暗くても見える物体だけ | 「誰か」(`Unidentified`) | `SeesNothing` |
| 真っ暗 | `SeesNothing` | 暗くても見える物体だけ | いるのも分からない | `SeesNothing` |

隣の見え方は、見る人の場所ではなく隣の場所の明るさで決める。真っ暗な場所から、明るい隣の人は見える。灯りを持った人が暗い隣にいれば、隣は薄暗くなり人影で見える。見る人ごとの違いは `Perceiver.sight_into_next_spot` が持ち、去った人 (`DepartedPerceiver`) は自分の場所と同じく明るさに関わらず `SeesClearly` で見る (#2040)。

## 音

```python
@final
@dataclass(frozen=True)
class SoundLevel:                         # 0 以上
    value: int

    def weakened_by(self, loss: SoundLoss) -> "SoundLevel": ...   # 0 で止まる
    def is_below(self, other: "SoundLevel") -> bool: ...

@final
@dataclass(frozen=True)
class SoundLoss:                          # 0 以上
    value: int

    def plus(self, other: "SoundLoss") -> "SoundLoss": ...

@final
@dataclass(frozen=True)
class PassageInState:
    passage: PassageDeclaration
    state: PassageStateName

@final
@dataclass(frozen=True)
class SoundLink:
    ends: tuple[SpotId, SpotId]           # 向きを持たない。どちらの端で鳴った音も反対の端へ届く
    loss: SoundLoss                       # 通路ごとの減衰 + 通路の状態の減衰

@final
@dataclass(frozen=True)
class SoundNetwork:
    links: tuple[SoundLink, ...]

    @classmethod
    def through(cls, passages: Iterable[PassageInState], per_passage: SoundLoss) -> "SoundNetwork": ...
    def spread(self, origin: SpotId, start: SoundLevel, stop_below: SoundLevel) -> SoundReach: ...
        # 減衰の合計が最も小さい道で届く。聞こえる下限を下回ったら広げない

@final
@dataclass(frozen=True)
class SoundReach:
    levels: Mapping[SpotId, SoundLevel]

    def level_at(self, spot: SpotId) -> SoundLevel | NotReached: ...

@final
@dataclass(frozen=True)
class NotReached: ...

class Loudness(Enum):
    WHISPER = "WHISPER"
    NORMAL = "NORMAL"
    LOUD = "LOUD"
    VERY_LOUD = "VERY_LOUD"

HearingQuality = HearsClearly | HearsMuffled | HearsFaintly | HearsNothing
```

音の届き方は、出来事が確定した後の通路の状態で計算する (扉を開けた音は、開いた扉を通る)。

作者の出来事の場所の知らせ (`SightAt` / `SoundFrom`) では、どこにいたかを効果の前の世界で決め、場所の様子 (明るさ、通路が開いているか) を効果の後の世界で決める (D2207)。効果を当てる前の人ごとの居場所 (`PeopleWhoWereThere`) が発火のイベントの `present` に載り、刺激は知覚する人をその居場所に置き直してから聞く。崩落で北の坑道から入口へ押し出されたゲンには、北の坑道の「天井が崩れ落ちた」が届き、崩れる音も北の坑道で聞いたものとしてくぐもらずに届く。効果で北の坑道へ押し込まれたナツには届かない。効果で死んだ人・外れた人は、効果の前の居場所にいたが知覚できなくなった人 (`PersonGoneFromThePlace`) になり、記録に「死んでいる」「世界から外れた」で残る。採らなかった読み方は、居合わせたかだけを効果の前で決め、聞く人の居場所を効果の後にするもので、崩落の真下にいたゲンに入口からのくぐもった音が届いてしまう。行為や到着から作る刺激は、届けるときの居場所のまま (`WhoeverIsThere`) にする (行為の側は #2216)。
`HearingValues` は `WorldRules` にある ([world_design.md](world_design.md))。聞こえる刺激で人が分かるのは声 (話す) だけ。物音の文の人のプレースホルダーはいつも `Unidentified`。ささやきは、鳴った場所にいる宛先にははっきり、同じ場所のほかの人には、去った人も含めてかすかに届く。かすかなときの文はくぐもったときと同じ (`muffled` を `unidentified()` で当てる)。「N 名に届いた」も同じ計算で数え、倒れている人は入れない。

## 倒れている間のこと

```python
@final
@dataclass(frozen=True)
class MissedNotice:
    text: TextWithAssignedPeople
    happened_at: WorldTick
```

ためる集約 `MissedNotices` は [world_state.md](world_state.md)。

## 場面

```python
@final
@dataclass(frozen=True)
class SeenPerson:
    person: PersonRef | Unidentified
    section: SpotSectionId | OpenArea     # 籠の中にいる、など
    visible_items: tuple[ItemInstanceId, ...]   # 起きている人は手に持っている物だけ。倒れた人と死んだ人は持ち物すべて

@final
@dataclass(frozen=True)
class PresentPerson:                      # その場所にいる人。見えるかはまだ決まっていない
    person: PersonRef
    section: SpotSectionId | OpenArea
    held_items: tuple[ItemInstanceId, ...]
    all_items: tuple[ItemInstanceId, ...]

@final
@dataclass(frozen=True)
class SpotContents:                       # その場所にあるもの。ユースケースが集める
    spot: SpotDeclaration
    passages: tuple[ContainedPassage, ...]
    sections: tuple[SpotSectionDeclaration, ...]
    objects: tuple[ContainedObject, ...]
    ground_items: tuple[ItemInstanceId, ...]
    shops: tuple[ContainedShop, ...]
    people: tuple[PresentPerson, ...]
    bodies: tuple[PresentPerson, ...]

@final
@dataclass(frozen=True)
class ContainedObject:                    # 現れているかも持つ。隠れた物を場面から外すのは seen_with
    declaration: ObjectDeclaration
    revealed: bool
    look: DescriptionText | NoLook        # ユースケースが集めるときに WorldDesign.looks_of(物).look_now で決める (#2067、#2070)

@final
@dataclass(frozen=True)
class SeenObject:
    declaration: ObjectDeclaration
    look: DescriptionText | NoLook        # 場面には説明に続けてこの文を出す (「北の坑道の水門: 鉄の水門。開いていて、水の流れる音がする」)

@final
@dataclass(frozen=True)
class ContainedShop:                      # その場所の店。ユースケースが Shop から集める (D2224)
    shop: ShopId
    keeper: PersonRef | ScenarioShopkeeper # 人の店は持ち主。作者の店は ScenarioShopkeeper(name: DisplayName) で、宣言の keeper_name を持つ
    look: ShopLook
    is_open: bool
    selling: tuple[ShopLine, ...]
    buying: tuple[ShopLine, ...]

@final
@dataclass(frozen=True)
class SeenShop:                           # 場面に出す店。「トムの店: 焼きたてのパンが並ぶ小さな露店」と品目
    shop: ShopId
    label: TextWithAssignedPeople         # ShopTexts の person_shop_label / scenario_shop_label。持ち主の呼び名は見る人ごとに当てる
    look: ShopLook
    is_open: bool                         # 閉じた店は closed_mark を添え、品目を出さない
    selling: tuple[ShopLine, ...]         # 品物の名前は宣言の名前、続けて数・単価・説明
    buying: tuple[ShopLine, ...]

@final
@dataclass(frozen=True)
class ContainedPassage:
    passage: PassageInState
    revealed: bool

@final
@dataclass(frozen=True)
class NeighborSight:                      # 隣の場所に見える人。SurroundingsSenses.neighbor_at(隣) が集めた NeighborContents の seen_with(見え方) で作る (#2040)
    spot: SpotId
    people: tuple[SeenPerson, ...]        # 立っている人。見分けられれば PersonRef、人影なら Unidentified
    fallen: tuple[SeenPerson, ...]        # 倒れている人と死んだ人

    def identifies(self, person: PersonHandle) -> bool: ...   # 見分けて見えている人か

@final
@dataclass(frozen=True)
class VisibleSurroundings:
    spot: SpotDeclaration
    sight: SightQuality
    shows_description: bool               # 真っ暗なら説明を出さず、音と気温だけ
    passages: tuple[PassageInState, ...]  # 真っ暗でも出す (手探りで分かる)
    sections: tuple[SpotSectionDeclaration, ...]
    objects: tuple[SeenObject, ...]
    ground_items: tuple[ItemInstanceId, ...]
    shops: tuple[SeenShop, ...]           # SeesClearly のときだけ。店は暗くても見える物体にならない (D2224)
    people: tuple[SeenPerson, ...]
    bodies: tuple[SeenPerson, ...]        # 倒れている人と死んだ人
    distant_views: tuple[DescriptionText, ...]  # 場所の遠景 (DistantViewsDeclaration) のうち、いま条件の満たされた文。真っ暗なら seen_in_dark の文だけ (D2040-2)
    neighbors: tuple[NeighborSight, ...]  # 見通せる通路の向こうの場所 (隣) に見える人 (#2040)

    @classmethod
    def seen_with(cls, sight: SightQuality, contents: SpotContents, conditions: SceneConditions, neighbors: tuple[NeighborSight, ...] = ()) -> "VisibleSurroundings": ...
        # 現れていない物と通路 (hidden_until_revealed) は出さない。暗い・真っ暗では、暗くても見える物体 (seen_in_dark) だけ
        # 地面の品物と人の持ち物は SeesClearly のときだけ出す (暗いときは持ち物を出さない)。区画と通路は真っ暗でも出す (手探りで分かる)

    def perceived_by(self, viewer: PersonId, texts: SurroundingsTexts, at: WorldTick) -> tuple[Perceived, ...]: ...
        # 場面の人と倒れた体を、SurroundingsTexts.scene_as_seen の 1 つの文にした見える知覚。倒れた体は、生きている人 (down) と死んだ人 (dead) に分けて渡す。人も倒れた体もいなければ空 (#2154、D2548)

    def next_spot_where_seen(self, person: PersonHandle) -> SpotId | None: ...
        # 通路の向こうに見分けて見えている人の居場所。話す相手が隣にいるときの断り (ListenerNextDoor) に使う (#2040)
```

- 見渡す (`LookAround`) と、見渡す人のいる場所の場面を返す。見渡す本人は場面の人に入れない。去った人 (`DepartedPerson`) は誰の場面にも出さない。倒れた体は、その場所の体 (`PersonBody`) のうち倒れた人と死んだ人。去った人が見渡すと、明るさに関わらず `SeesClearly` で見る。移動中の人、倒れている人、去った人として動かない世界の死んだ人には場面が無い (`NothingInView`) (#2154)
- モンスター (`SeenMonster`) は [monster.md](monster.md)
- 通路の説明: 説明を書いた通路 (`PassageDeclaration.description` が `DescriptionText`) だけ、接続先の行の後ろに `SceneTexts.destination_description` (「 — 説明」) を付ける。物の行 (`object` / `object_without_look`) と同じ形。説明を書かなかった通路 (`NoPassageDescription`) の行は、名前・行き先・通れるかだけで終わる。場所の説明と同じく、真っ暗なとき (`shows_description` が偽) は付けない。通路そのものは真っ暗でも出す。隣に見える人を足す行では、説明が先で、その後ろに「(隣の場所) に、〜の姿が見える」が付く (D2504)
  ```
  接続先:
    - "北の竪坑の底と北の坑道の道" → "北の竪坑の底"（通行可）
    - "防火扉" → "南の坑道"（通行可） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。  南の坑道の薄暗がりに、人影が 1 つ見える
  ```
- 遠くの風景は、場所ごとに作者が書いた文 (`DistantViewsDeclaration`。`DistantView` の `when`・`text`・`seen_in_dark` の並び) から、いま条件の満たされた文を書いた順に全部出す。条件は物の見え方と同じく世界の状態だけで決まるので、同じ場所の人には同じ景色が見える。真っ暗でなければ (明るい・薄暗い・暗い) 全部出し、真っ暗なときは暗くても見える印 (`seen_in_dark`) のある遠景だけを出す。物の `appearance.seen_in_dark` と同じ考え方。場面の無い人 (移動中・倒れている) には出ない。去った人は明るさに関わらず見る。座標・方角・目立ち方からの計算はしない (D2040-2)
- 遠くの場所が見える仕組みは、#2040 で仕組みの違う 2 つに分けた。隣の場所が見えること (`NeighborSight`) と、作者が場所ごとに書く遠くの風景 (`DistantViewsDeclaration`)。どちらも下の通り
- 隣の場所: 見えている通路 (現れていて、ここから出られる向き) のうち、いまの状態が見通せる (`PassageStateDeclaration.see_through`) ものの向こうの場所が隣になる (`SpotContents.spots_seen_beyond`)。同じ場所へ通路が 2 本あっても隣は 1 つ。隣にいる人を、隣の明るさの見え方 (`Perceiver.sight_into_next_spot`) で見て、その場所へ続く見通せる通路の接続先の行の後ろに出す。見分けられれば名前の穴で「鍛冶場に、ミオとゲンの姿が見える」(人の番号順。2 人は「と」、3 人以上は読点でつなぐ)、人影なら「鍛冶場の薄暗がりに、人影が 2 つ見える」、見えなければ何も足さない。倒れている人と死んだ人は、立っている人と分けて「鍛冶場に、ミオの姿と、倒れているゲンが見える」「鍛冶場の薄暗がりに、人影が 1 つ、倒れた人影が 1 つ見える」と出す。遠目では死んでいるか分からないので、死んだ人も「倒れている」。どの文も、隣の場所の名前 (同じ行の行き先と同じ名前) から始める (D2590)。見通せない状態の通路の行には足さない。文は `SceneTexts` の `seen_beyond` / `seen_beyond_with_fallen` / `fallen_seen_beyond` / `names_joiner_for_two` / `names_joiner` / `shapes_beyond` / `shapes_beyond_with_fallen` / `fallen_shapes_beyond`
  ```
  接続先:
    - "鍛冶場への道" → "鍛冶場"（通行可）  鍛冶場に、ミオとゲンの姿が見える
    - "中層への坑道" → "中層の分岐"（通行可）  中層の分岐の薄暗がりに、人影が 1 つ見える
    - "防火扉" → "南の坑道"（通行不可 — 防火扉に閂が掛かっている）
  ```
- 隣に出すのは人だけ。物、地面の品物、店、モンスターは出さない。去った人は出さない。隣で起きた行為 (目撃・音以外の見える刺激) も届けない。届けると扉越しの目撃になり、明るさ・距離の見え方を決め直す話になるため。隣の人は、着いたときなどに渡す場面の観測 (`perceived_by`) にも入れない (#2040)
- 隣に見える人は行為の対象の候補にならない。候補は自分の場所の場面 (`people`、`bodies`) に出ているものに限る ([action.md](action.md))。話すの `to` に隣に見分けて見えている人を書くと、「ゲンは鍛冶場にいて、ここにはいない」(`ListenerNextDoor`) で to を外す。ささやきは断る (D2406)
- 持ち物、体の状態、時刻は、見えているものではなく自分が知っていること。場面に入れず、知覚を通さずに集約から読む。複数の集約にまたがるものはドメインサービスにする
- 店は物と同じ見え方の決まりに従う。明るい・薄暗いときだけ場面に出し、暗い・真っ暗では出さない。物の `seen_in_dark` にあたる例外は店に無い。場面に出ない店とは売り買いできない ([action.md](action.md))。店に預けた品は地面の品物でも人の持ち物でもないので、`ground_items` や `visible_items` に入れず、品目の数としてだけ出す (D2224)
- 場面は「何が見えるか」だけを持つ。「何ができるか」は `AvailableActions` ([action.md](action.md)) が持ち、行為の対象の候補は場面に出ているものに限る
- 人が着いたことは、行為ではなく `OccupantEnteredSpotEvent` から、`BuiltInActionPerceptions.arrival` の文で、着いた場所にいた人へ刺激を作る。文には `{origin}` (来た場所の名前)・`{passage}` (通ってきた通路の名前)・`{destination}` (着いた場所の名前) を書ける (D2268-15)。着いた本人には届けない (本人には場面が渡る) (#2061)
- 瞬間移動で着いたこと (`origin` が `Teleported`) は、`arrival` の文を使わない。効果 `teleport` に作者が着いたところの見え方 (`seen_arriving`) を書いたときだけ、その宣言 (`SeenArriving`) で着いた場所にいた人へ見える刺激と聞こえる刺激を作る。書かなければ何も作らない (`NotSeenArriving`)。見え方の決まりはふつうの目撃と同じ (明るければ誰か分かり、暗ければ人影、真っ暗なら見えない)。着いた本人には届けない。移されたのが倒れている人・死んだ人・去った人なら、刺激を作るときの世界の状態を見て作らない (`WorldDesign.arrival_stimuli`)。宣言は効果から `Whereabouts.teleport` に渡し、着き方 `Teleported(seen_arriving)` に載せてイベントで運ぶ。見える刺激は、同じまとまりのほかの知覚と重なっても届ける (`always_delivered`)。`for_everyone` で何人も移すと、着いた人 1 人ごとに届く。音は 1 つにまとまる (D2487)
- 話すことは、声の大きさ (`Whisper` / `OrdinaryVoice` / `Shout`) ごとの宣言 (`BuiltInActionPerceptions.speech`) で刺激を作る。音の大きさも、その宣言の `loudness` を使う (#2061)
- 品物の時間が切れて消えたこと (`ItemRanOutEvent`) は、持っていた本人には本人の体の刺激、地面にあったときはその場所の見える刺激として、`Lasts.ended_text` で作る。店にあったとき (`KeptInShop`) はこのイベントから刺激を作らず、`ShopItemsRanOutEvent` から持ち主への知らせだけを作る。`ItemRanOutNotice` は刺激の並び (`tuple`) を返し、`when_kept_in_shop` は空を返す (D2224)。暗くなったことは `DeliverDarkeningHandler` が別に届ける (#2068)
- 着いたとき、起き上がったとき、その場所の明るさが上がったとき (灯した、夜が明けた、明かりを持った人が来た) は、場面の人、倒れた体、モンスターを 1 つの観測にして渡す (`DeliverSurroundings`)。明るさが上がったかは、出来事の前後の `LightingConditions` を比べて決める
- 場面の観測は、いる側の文だけを people_here、down_here、dead_here の順につなぐ。倒れている人は「{people}が倒れている。」、死んだ人は「{people}が倒れたまま、息をしていない。」で、同じ場所にいれば暗くても生死は分かる (暗いときは「誰かが倒れたまま、息をしていない。」)。【現在地と周囲】の一覧の「(倒れて動かない)」「(死亡している)」と同じことを言う。隣の場所の遠目の文は、生死を分けない (D2548)。人も倒れた体もいなければ (真っ暗も含む) 観測を出さない。品質は見え方 (`SeesClearly` / `SeesShapes`) のまま、目立つ知らせにはしない (#2154)
- 起き上がった人には、「目が覚めた」(`SurroundingsTexts.waking`、本人の体の刺激、目立つ) → たまった知らせ (ためた順、`NoticedOnWaking`、目立たない) → 場面 の順に渡す。たまった知らせも目が覚めた時刻の観測にする。Being の短期記憶は同じ環境の観測を時刻で安定に並べ直すので、倒れている間の時刻で渡すと「目が覚めた」より前に記憶に入るため。いつ起きたかは作者の `noticed_later` の文が表す (#2154)
