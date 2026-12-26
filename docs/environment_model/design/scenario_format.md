# シナリオの形式 (YAML)

シナリオの作者 (人と LLM) が書く形式。読み込む側 (infrastructure) が、ここから名詞と動詞の宣言 ([world_design.md](world_design.md)) を作り、`WorldDesign.compose` に渡す。決めた経緯は #2052。

## 決まり

- 1 つのシナリオは 1 つの YAML ファイル。共通の部品は `includes:` で取り込む
- 名前で指すものは、欄の値ではなく、地図 (mapping) の鍵に書く (`spots: { lift_landing: { ... } }`)。鍵が `SpotId` などの宣言の名前になる。同じ鍵を 2 回書くと、YAML を読む時点で `DesignFlaw` にする
- 作者は、名詞の中に、その名詞に付く動詞を書いてよい (物の中に操作、区画の中に出入り)。読み込む側が名詞と動詞に分ける (#1990)
- 宣言の型は既定値を持たない。書かなかった欄は、読み込む側が共通の部品 (データ) の既定で埋める (#2029 の E2)。埋めたものは `DesignWarning` にしない。作者が書くべきなのに書かなかったもの (知覚の文など) だけを `DesignWarning` にする
- 誤りの場所 (`DesignLocation`) は、宣言の種類・名前・欄と、どのファイルに書いたか (シナリオか、取り込んだどの共通の部品か) で表す。誤りの文の先頭にもファイルの名前が出る。`defaults:` で埋めた欄の誤りは、埋めた宣言ではなく `defaults:` を書いた場所を指す。書き忘れた欄は、いちばん近い書かれた親を書いたファイルを指し、どこにも無ければシナリオのファイルを指す。YAML の道筋 (`spots.lift_landing.objects.lift_panel.interactions.start_lift.precondition`) は、`DesignLocation("object", "lift_panel", "interactions.start_lift.precondition")` に写す
- 文の中の人は、`{actor}` `{target}` `{chosen_by_group}` `{each_person}` だけ。物や場所の名前は、作者が文に直接書く。組み込みの行為の知覚の文だけは、物や行き先の呼び名を書ける (下の「共通の部品」)

## 一番上の欄

```yaml
includes: [common/ja_default.yaml]    # 共通の部品。断りの文の表、組み込みの行為の知覚の文、知覚の既定の文、行為の長さなど
introduction:                         # WorldIntroduction。全員に同じ。人ごとの目的は登場人物に書く
  text: ...                           # 導入
  premises: ...                       # 世界の前提の箇条 (D2222)
rules: { ... }                        # WorldRules。includes の既定を、書いた欄だけ上書きする
time: { day_night: ..., weather: ... }
flags: { ... }
groupings: { ... }                    # 分け方と、その中の集まり
spots: { ... }                        # 場所。中に区画・物・見つかる物を書く
passages: { ... }
item_specs: { ... }
status_effects: { ... }               # かかっているあいだ毎 tick 痛手を受ける状態 (毒、煙など。D2014)
monster_kinds: { ... }                # モンスターの種類 (monster.md)
monster_spawns: { ... }               # どこに何匹いるか
characters: { ... }
shops: { ... }                        # 作者が持ち主の店 (ScenarioShopDeclaration、D2224)
world_stages: { ... }
initial_stage: ...                    # 最初の段階の名前。world_stages を書いたら必須、書かなければ NoWorldStages
group_decisions: { ... }
outcomes: { ... }
happenings: { ... }
reactions: { ... }
person_interactions: { ... }          # 殴る、盗むなど、人への操作
ending: { ends_when: ... }            # 省くと勝ち負けの無い世界 (NoEnding)。巡りの上限で止まるまで続く (D2293)
refusal_texts: { ... }                # RefusalTexts。ふつうは includes から取り込み、行を書き換える
built_in_action_perceptions: { ... }  # 組み込みの行為ごとの知覚 (行為は travel、hand_over などの snake_case)
action_texts: { ... }                 # ActionTexts。組み込みの行為ごとの、本人の記録の文。ふつうは includes から取り込む (D2760)
interaction_texts: { ... }            # InteractionTexts。操作の種類ごとの、本人の記録の文。ふつうは includes から取り込む (D2760)
surroundings_texts: { ... }           # SurroundingsTexts。場面 (people_here、down_here、dead_here、joiner、scene) と、waking の知らせの文
briefing_headings: { ... }            # BriefingHeadings。入るときの案内の見出し (introduction、premises、known_facts)。ふつうは includes から取り込む
shop_texts: { ... }                   # ShopTexts。店の呼び名と、持ち主への知らせの文。ふつうは includes から取り込む (D2224)
monster_perceptions: { ... }          # モンスターのしたことの知覚の既定。現れた (appeared、{origin})・去った (left、{destination})・襲った (attacked、{target} は襲われた人。target に本人への文が要る)・逃げた (fled)・死んだ (died、{actor} は倒した人)・その場に湧いた (emerged)・その場から消えた (vanished)。どれも {monster} に呼び名。ふつうは includes から取り込む (D2420-3、D2421-2、D2421-3、D2602)
monster_health: [ ... ]               # 獣の傷の具合の境と文 ({ at_least, text } を高い順に。最後は at_least: 0)。ふつうは includes から取り込む (D2420)
monster_doing: { ... }                # 獣の状態ごとの、いましていることの文 (resting・investigating・chasing・searching・returning・fleeing)。ふつうは includes から取り込む (D2420)
defaults: { ... }                     # 書かなかった欄の既定。下の「書かなかった欄」
perception_defaults: { ... }          # 書かなかった知覚の文の既定。下の「書かなかった欄」
```

宣言に無い欄を書くと `DesignFlaw` にする (綴り違いを見逃さない)。

## 条件と効果の書き方

木の 1 つの節は地図で、種類を表す鍵をちょうど 1 つ持つ。鍵が種類 (条件や効果の型の名前を snake_case にし、`Condition` / `Effect` を外したもの)、値がその欄。欄が 1 つだけの種類は、値に直接書いてよい。条件の節だけは、種類の鍵と並べて `failure_text` を書ける。種類の鍵が 0 個か 2 個以上の節は `DesignFlaw`。

```yaml
precondition:
  all_of:
    - flag_is_raised: generator_running        # 欄が 1 つなら直接
    - has_item: { who: actor, item_spec: lift_key, count: 1 }
  failure_text: 操作盤の鍵穴に合う鍵を持っていなかったか、機械が動いていなかった。
```

- `failure_text` は、その節の欄と並べて書く。条件を置いた場所の根には必ず書く (#2029 の B1)
- `failure_text` は、断られた本人が自分の行動のすぐ後に見て分かった過去の出来事として書く (例「水門はもう開いていた。」「把手を引いても、籠はぴくりとも動かなかった。」)。今の様子を伝えたい文も過去形にする (「中は空だった。」)。読み込みで「た。」で終わるかを確かめ、外れたら `DesignFlaw` (D2351)
- `success_text` は見張らないが、同じく過去の出来事として書く (例「閂を外した。」)
- 主語は `actor` `target` `chosen_by_group` `each_person` と、名指しの人 (`{ named: haru }`)

## 宣言ごとの欄

欄の名前は、宣言の型の欄の名前と同じ。名詞の中に書く動詞の欄 (場所の `distant_views`、物の `interactions` と `looks`、区画の `access`、通路の `condition`、品物の `use` と `interactions`、段階の `when_entered` と `when_left`、集団の決定の `voters` から `when_undecided`) は、読み込む側が動詞の宣言に分ける。

| 書く場所 | 欄 |
|---|---|
| `flags.<名前>` | `initially_raised`。旗の意味は YAML のコメント (`#`) に書く |
| `spots.<名前>` | `name`, `description`, `atmosphere` (`lighting`, `outdoor`, `temperature`, `ambient_sound`, `smell`), `allows_shops` (人が店を出せるか。書かなければ偽), `distant_views` (遠景。`- { when, text, seen_in_dark }` の並び。`when` を書かなければいつも見える。`seen_in_dark` を書かなければ偽。書かなければ空), `sections`, `objects`, `discoverables` |
| `spots.<場所>.sections.<名前>` | `name`, `capacity` (`null` は定員なし), `reachable_objects`, `access` (`enter_label`, `leave_label`, `enter_text`, `leave_text`, `exertion`, `duration`, `entry_condition`, `perceived_as`) |
| `spots.<場所>.objects.<名前>` | `name`, `description`, `appearance` (`seen_in_dark`, `hidden_until_revealed`), `state_keys`, `interactions`, `looks` (`- { when, text }` の並び。`text` には世界の値を差し込める。書かなければ空) |
| `spots.<場所>.discoverables.<名前>` | `found_text` (見つけた本人が知ったことになる。書ける名前は `{actor}` だけで、「。」で終える。1 回で複数見つかると宣言の順につなぐ), `condition`, `when_found`, `finding` (`once_in_world` / `once_per_person`) |
| 操作 (`interactions.<名前>`、`person_interactions.<名前>`) | `display_label`, `precondition`, `effect`, `success_text`, `exertion`, `actor_requirement`, `perceived_as`, `reaches_unseen`, `duration`, `arguments` |
| `passages.<名前>` | `name`, `description` (書かなくてよい。書けば場面の接続先の行の後ろに「 — 説明」で出る。共通の部品の既定は `null` で、説明なし。名前と行き先の言い換え (「AからBへ続く道。」) は書かない。見た目・状態・通りにくさなど、名前から分からないことだけを書く。D2504), `ends` (2 つ), `two_way`, `travel_ticks`, `states` (`<状態>: { display_name, traversable, sound_loss, see_through }`。`see_through` はその状態で向こうの場所を見通せるか (#2040)。状態を書いた通路は `see_through` も書き、書かなければ `DesignFlaw`。共通の部品は `passage_state` の既定を持たない), `initial_state`, `hidden_until_revealed`, `condition` (書けば `PassageTraversalDeclaration`) |
| `item_specs.<名前>` | `name`, `description`, `state_keys`, `lights_up` (`null` か `{ key, value }`), `hands_needed`, `interactions`, `use` (書けば `ItemUseDeclaration`), `lasts` (`{ ticks, ended_text }`。書かなければ消えない) |
| `status_effects.<名前>` | `name`, `damage_per_tick` (1 以上), `feels` (かかっているあいだ本人の身体の状態に出る文), `began_text`・`ended_text` (かかった本人、終わった本人に届く文)。`seen_as` (かかっているあいだ、ほかの人の一覧のその人の行に `(青ざめている)` の形で出る見え方。書かなければ出ない)。どの文も空にできず、人の穴も書けない。付けるのは、獣の攻撃 (`monster_kinds` の `attack.add_status_effect`、D2651) と、効果 `add_status_effect: { who, status_effect, ticks }` (`ticks` は 2 以上。書いた数だけ痛手を受ける)、治すのは効果 `cure_status_effect: { who, status_effect }`、かかっているかは条件 `has_status_effect: { who, status_effect }`。倒れた人を起こして治す操作では、治す効果を `revive` より先に書く (後に書くと、終わりの文が「目が覚めた。」より前に届く)。出来事で付け直すなら、`ticks` は付け直す間隔より長く書く (同じか短いと、付け直すたびに終わりの文と始まりの文が並ぶ)。書かなければ状態の無い世界 (D2014) |
| `groupings.<名前>` | `visibility`, `changes`, `groups` (`<集まり>: { members_know_each_other }`) |
| `monster_kinds.<名前>` | `name`, `description` (場面の獣の行の後ろに「 — 説明」で出る。D2504), `max_hp`, `attack` (`{ damage, every, add_status_effect }`。`every` は 1 以上。`add_status_effect` は `{ status_effect, ticks, chance }` で、当たるたびに `chance` の見込みでその状態が付く。3 つとも書く。`ticks` は 2 以上で、`every` より長く書く (同じか短いと、噛まれるたびに終わりの文と始まりの文が並ぶ)。`add_status_effect` を書かなければ何も付かない。D2651), `senses` (`{ sees_in_dark, hears_from }`。`hears_from` は音の大きさの名前 `whisper` / `normal` / `loud` / `very_loud`), `temperament` (`hostile` / `territorial` / `retaliating` / `timid`), `flees_below` (`never` か 0 から 1 の割合), `gives_up_after`, `drops` (`- { item_spec, count, chance }`。`count` は 1 以上。`chance` を書かなければ必ず落とす。`drops` を書かなければ落とす物なし), `perceptions` (`{ appeared, left, attacked, fled, died, emerged, vanished }` のうち書きたい行だけ。書いた行だけ、その種類で共通の部品の `monster_perceptions` を書き換え、書かなかった行は共通の部品のまま。D2420-3、D2421-2) |
| `monster_spawns.<名前>` | `kind` (`monster_kinds` の名前), `count` (1 以上), `home` (ねぐら。`territory` の中), `territory` (場所の一覧。空にしない。ねぐらと縄張りの中の通路で行き来できる場所だけ), `present_while` (条件。成り立つあいだだけ世界にいる。世界の状態だけで決まる条件に限り、`chance` や行為をした人は読めない。書かなければ世界の始まりからずっといる。D2602)。獣は縄張りの外へは出ない |
| `characters.<名前>` | `appearance`, `spawn_spot`, `initial_items`, `initial_held`, `initial_groups`, `knows_at_start`, `max_hp`, `pack_capacity`, `initial_gold` (書かなければ 0), `known_facts` (必須), `objective` (任意。省くと【現在の目的】を出さない、D2293), `being` (必須。`name`, `first_person`, `speech`, `traits`, `values`, `fears`, `background`。必須は `name` だけ) |
| `shops.<名前>` | `spot`, `keeper_name`, `look`, `selling`・`buying` (`<品物>: { count, unit_price, note }`。`count` は数か `unlimited`、`note` は書かなければ無し), `gold` (数か `unlimited`) |
| `world_stages.<名前>` | `allowed_actions` (`all` か一覧。一覧には組み込みの行為の名前と `{ interaction: <名前> }` を並べる。作者の操作は、種類 `interact_with_object` (物への操作)・`interact_with_carried_item` (持ち物への操作)・`interact_with_person` (人への操作) を書くとその種類の操作を全部許し、`{ interaction: <名前> }` で書くとその操作だけを許す。両方書けば、どちらかに当たる操作を許す。操作を足しても書き忘れないよう、全部許す段階は種類で書き、絞る段階だけ名前で並べる、#2509), `told_when_not_allowed` (`allowed_actions` を一覧で書いたときは必須、`all` のときは書かない。許さない行為を選んだとき、`refusal_texts.common_rules.not_allowed_in_this_stage` に続けて言う、今できること。許さない行為は【選べる操作】に並ばない。空は書けない。人の穴 `{actor}` は書けず、文字のまま出る、#2511), `when_entered`, `when_left` |
| `group_decisions.<名前>` | `name`, `abstain_allowed`, `reveals_ballots` (真なら結果の知らせのあとに誰が誰に入れたかを続ける), `voters`, `choices`, `when_decided` (`{ announcement, effect }`。文に書けるのは集計の `{tally}` と選ばれた人の `{chosen}`), `when_undecided` (`{ announcement, effect }`。文に書けるのは `{tally}`)。始まりの知らせの欄は無く、`start_group_decision` と同じ効果の並びに `announce` を書く (D2636)。結果の知らせは世界にいる全員 (去った人を含む) に、票を入れたときの残りの人数は投票する人に届く (D2503) |
| `outcomes.<名前>` | `announcement` (結末が決まった本人だけに届く。文の `{each_person}` が本人。`{each_person}` を書かない文はそのまま届く。ほかの人の穴を書けば、直し方を言って読み込みが止まる、#2510) |
| `happenings.<名前>` | `condition`, `effect`, `once`, `notice` |
| `reactions.<名前>` | `condition`, `when_becomes_true`, `when_becomes_false` |
| `time` (必須) | `day_night` (`null` か `{ ticks_per_day, starts_at, phases: { <段階>: { begins_at, dark, announcement, audience } } }`。`announcement` には人の穴を書けない (時間帯には当てる人がいない。書けば読み込みが止まる、#2510)。`audience` は人の選び方 `{ where }` か `everyone_awake`。共通の部品の `defaults.day_phase` で `everyone_awake` にしてある), `weather` (`null` か `{ initial, changes, obscuring }`。`changes` は `null` か `{ ticks, transitions }`、`transitions` は `{ <今>: { <次>: 重み } }`。天候が変わる世界では作者が必ず書く (D2621-2))。天候と昼夜の無い世界でも `null` と書き、欄そのものが無ければ `DesignFlaw`。書き忘れを「無い」として通さないため、`defaults:` でも埋めない |
| `rules` | `tend` (`null` か `{ revive_hp_rate }`), `fatigue`, `hunger` (`null` か空腹の決まり), `death`, `departed_persons_act`, `name_tags`, `hearing`, `action_durations`, `person_max_hp`, `pack_capacity`, `person_attack_damage` |

書いても世界で何も起こさなかったので無くした欄 (#2504): `flags.*.meaning`、`groupings.*.name`、`groupings.*.groups.*.name`・`shared_description`、`outcomes.*.name`、`world_stages.*.name`・`description`、`monster_kinds.*.wander_chance`、`time.weather.announce_changes`、`surroundings_texts.darkening`。こっそりの欄 (`allows_stealth`、`rules.stealth`) も同じ理由で無くした (#2625)。書くと、その欄の場所で、直し方を言って読み込みが止まる。

値の書き方:

- 列挙 (`lighting`、`loudness`、`ActionKind` など) は名前を小文字の snake_case で書く (`very_dark`、`hand_over`)
- 「無い」を表す型 (`NoSmell`、`NoCapacity`、`Silent`、`NoFailureWitness`、`NoNotice`、`NotSeenInDim` など) は `null`
- 雰囲気を変える効果 (`change_atmosphere`) で書かなかった欄は変えない (`Unchanged`)。`null` は「無くす」
- 状態の鍵は `<名前>: { kind, initial }`。`kind` は `flag` / `count` / `written_text` / `{ choice: [...] }` / `{ stock: { capacity, refills_every } }` (`refills_every: null` は補充しない)。`initial` は種類に合わせて真偽・数・選択肢の名前で、書いた文の鍵は `null`
- 状態の鍵を指すときは `<物か品物>.<鍵>` (`lift_panel.power`、`lamp.lit`)
- 行為は組み込みの行為の名前か `{ interaction: <名前> }`。人の結末は結末の名前か `died`
- `exertion` は `uses_body` / `does_not_use_body`、`actor_requirement` は `living_only` / `living_or_departed`、`salience` は `notable` / `background`、`duration` は tick の数か `default`、操作の引数は `<名前>: { text: <何を書くか> }` / `<名前>: { item: <何を書くか> }`。品物の候補には、その引数を使う `move_item` の `from_who` の人の、見えている持ち物が並ぶ (`from_who: actor` なら自分の品、`target` なら相手の品)。どの `move_item` も使わない品物の引数と、人によって違う `from_who` から取る品物の引数は、読み込みで断る (D2637)。自分で書く値は、何を書くか (例: 金庫の番号) を【現在選べる対象引数】で案内するので、`text` とだけは書けない。何を書くかは【選べる操作】の行で半角の括弧に入れて出るので、半角の `(` `)` は書けず、読み込みで断る (#2476)。断りの文は引数を何を書くかの言葉で呼ぶので、1 つの操作の中で 2 つの引数に同じ言葉を書くと (`text` と `item` の間でも)、読み込みで断る。別の操作の引数となら同じ言葉でよい (#2482)
- 疲れは、体を使わずに過ごした 1 tick ごとに `rules.fatigue.recovery_per_tick` (共通の既定は 1) 取れる。待つ・話すあいだと `does_not_use_body` の操作の途中は取れ、`uses_body` の操作の途中と移動の途中は取れない。眠る・横になる操作は `does_not_use_body` と書く。書かないと、疲れが限界の人がその操作を断られて眠れない。眠っている途中も 1 tick ごとに取れるので、効果 `rest` の量はその分に上乗せされる (D2615)
- 操作の `success_text`、効果 `announce` の `text`、物の見え方 (`looks`) の `text` には、世界の今の値を差し込める。文を `{ text, reads }` と書き、`text` の `{名前}` の穴に、`reads` の同じ名前の読み方で読んだ値が入る (D2485)。`success_text` は効果を当てた後、`announce` はその効果を書いた位置の時点、`looks` は場面を組むときに読む
  - 読み方は `{ people_count: { where: <条件> } }` (選んだ人の数。`people_count_at_least` の `people` と同じ書き方) と `{ object_value: <物>.<鍵>, when_empty: <文> }` (数・在庫は数字、書いた文は本文) と `{ people_names: { where: <条件> }, written_as: <文>, when_empty: <文> }`
  - `people_names` は、選んだ人の名前を id の順に `written_as` の `{names}` に並べ、誰もいなければ `when_empty` を入れる。つなぎは共通の `group_decision_texts.name_separator`。どちらの欄も必須。`looks` は文字だけで組み、人の名前を当てるところが無いので、読み込みで断る (D2636)
  - 書いた文の鍵は空になりうるので `when_empty` が必須。数・在庫・人数には `when_empty` を書けない。旗と選択肢は値に言葉が無いので読めず、値ごとに `looks` を並べて書く
  - `reads` に無く人の名前でもない穴、穴の無い読み方、`actor` などの人の名前を付けた読み方は、読み込みで断る。`looks` には人の穴を書けない
  - `looks` の `text` も穴を持つ文として読むので、文字としての `{` `}` は `{{` `}}` と書く (`success_text` と同じ)
  - 計算はしない。「あと何分」のような値は、値ごとに `looks` を並べて書く
- 「灯りがあれば見える」は、場所の今の明るさを読む条件 `spot_is_lit: <場所>` で書く。照明・屋外の時間帯と天候・その場所の人が手に持った灯りをまとめた明るさが、場面に物が見える段 (明るい・薄暗い) なら真。停電の旗などで代えると、ランタンで照らした部屋でも見えないままになる (#2515)

```yaml
success_text:
  text: 位置表示盤には、食堂に {hall} 人、機関室に {engine} 人と出ている。
  reads:
    hall: { people_count: { where: { is_at_spot: { who: each_person, spot: hall } } } }
    engine: { people_count: { where: { is_at_spot: { who: each_person, spot: machine_room } } } }
```

- 効果 `announce: { audience: { where: <条件> }, text: <文か { text, reads }> }` は、居場所を問わず、`audience` で選んだ人に文を届ける (D2636)。相手も差し込む人も、`sequence` の中で書いた位置の時点の世界で選ぶ。`{actor}` を書いた文は行った人が要るので、出来事・反応に置くと `DesignFlaw`

```yaml
# 廃坑の山村の点呼。事務所の人に、坑道にいる人の名前を知らせる
effect:
  announce:
    audience: { where: { is_at_spot: { who: each_person, spot: office } } }
    text:
      text: "{actor}が点呼をした。{absent}"
      reads:
        absent:
          people_names: { where: { is_at_spot: { who: each_person, spot: shaft } } }
          written_as: "{names}の姿が無い。"
          when_empty: 全員そろっている。
```

- 知らせ (`notice`) は `sight_at: { spot, texts, salience }` / `sound_from: { spot, sound, salience }` / `announcement_to: { audience, text, salience }`
- 作者の店の「尽きない」は `unlimited` と書く (`UnlimitedSupply`)
- 体力 `max_hp` と荷 `pack_capacity` を書かない登場人物は、`rules` の `person_max_hp` と `pack_capacity` で始まる (#2055)

## 書かなかった欄

宣言の型は既定値を持たない。書かなかった欄は、読み込む側が `defaults:` の、その宣言の種類の欄で埋める。`defaults:` は共通の部品に書き、シナリオでも `includes:` と同じく鍵ごとに上書きできる。埋めるのは欄の 1 段だけで、地図の中までは重ねない (`passage.states` の既定は、`states` を書かなかった通路だけに入る)。

```yaml
defaults:
  flag: { initially_raised: false }
  distant_view: { when: { all_of: [] }, seen_in_dark: false }
  atmosphere: { outdoor: false, temperature: normal, ambient_sound: null, smell: null }
  passage:
    two_way: true
    states: { open: { display_name: 開いている, traversable: true, sound_loss: 0, see_through: true } }
    initial_state: open
    hidden_until_revealed: false
```

`includes:` の重ね方は地図を全階層で重ねるので、シナリオで `defaults.passage.states` を書くと、共通の部品の状態に足される。状態を置き換えたいときは、通路の `states` に直接書く。

種類は `flag` `spot` `distant_view` `atmosphere` `section` `section_access` `object` `appearance` `state_key` `discoverable` `interaction` `passage` `passage_state` `item_spec` `monster_kind` `monster_drop` `grouping` `group` `character` `shop_line` `world_stage` `group_decision` `outcome` `happening` `reaction` `perception` `sight_texts` `sound` `sight_at` `sound_from` `announcement_to` `day_phase` `weather`。知らない種類は `DesignFlaw`。

知覚 (`perceived_as`) の目撃の文 `witness`、音の文 `sound`、された人の文 `target` (人への操作だけ) を書かなかったときは、`perception_defaults:` の文で埋めて `DesignWarning` を残す。`sound: null` と書けば音の無い操作 (`Silent`) で、警告しない。

操作の知覚の文に書ける人の穴は、物・持ち物への操作では `{actor}`、人への操作では `{actor}` と `{target}`、区画の出入りでは `{actor}` と区画の呼び名 `{section}` だけ。ほかの穴 (書き違いを含む) は、その `perceived_as` を場所とする `DesignFlaw` で止める (#2510)。

知覚の宣言に知らせ (`announcement`) の欄は無い。知らせの相手は行為の前の世界で選ぶもので、操作や行為の知覚には選ぶ人がいないため。物・持ち物・人への操作 (`perceived_as`)・区画の出入り (`access.perceived_as`)・組み込みの行為・獣の知覚・瞬間移動の着いたところの見え方・`defaults.perception` のどれに `announcement` を書いても、`null` でも、その欄を場所とする `DesignFlaw` で止め、出来事か反応の `notice` に書くよう言う (D2495、D2497)。操作の結果をほかの人に知らせるときは、操作が上げた旗などで起きる出来事・反応の `notice` に `announcement_to` を書く。

物・持ち物への操作 (`objects.<物>.interactions`、`item_specs.<品>.interactions`) は、`witness: unseen` と書くと、同じ場所にいる人を含め、誰にも操作したところが見えない操作 (`SeenByNoOne`) になる (D2486)。目撃の文を書かなかったときとは別で、書かなければ上のとおり既定の文で埋まる。見えなくなるのは操作したところだけで、書いた `sound` は今どおり届き (`sound` を書かなければ既定の物音が届くので、無音にしたいときは `sound: null` と書く)、効果が起こした出来事や反応の知らせも今どおり届く。本人には `success_text` が返り、trace には行為として残る。次は `DesignFlaw` で止める: 失敗の目撃の文 `on_failure` と一緒に書く、人への操作 (`person_interactions`) に書く (相手には分かるはず)、区画の出入り (`access.perceived_as`)・組み込みの行為 (`built_in_action_perceptions`)・獣の知覚 (`monster_perceptions`)・瞬間移動の着いたところの見え方 (`teleport` の `seen_arriving`、D2487) に書く、`defaults.perception` や `perception_defaults` に書く (書き忘れた操作が黙って見えなくなるので、操作ごとに書く)。

```yaml
item_specs:
  control_terminal:
    interactions:
      cut_power:
        display_label: 配電を落とす
        success_text: 端末から主配電盤を落とした。
        perceived_as:
          witness: unseen          # 同じ場所にいる人にも、操作したところは見えない
          sound: null
        effect: { change_atmosphere: { spot: engine_room, lighting: dark } }
```

```yaml
perception_defaults:
  witness: { clear: "{actor}が何かをした。" }
  target: { clear: "{actor}があなたに何かをした。" }
  sound: { loudness: normal, clear: 物音がした。, muffled: かすかな物音がした。 }
```

## 共通の部品

日本語の世界の共通の部品は `data/scenarios/common/ja_default.yaml`。`rules`、`refusal_texts`、`built_in_action_perceptions`、`action_texts`、`interaction_texts`、`surroundings_texts`、`briefing_headings`、`perception_defaults`、`defaults` を書き、シナリオは `includes: [common/ja_default.yaml]` で取り込んで、変えたい行だけを書く。

- `rules` の値は [world_design.md](world_design.md) の `WorldRules` に書いた既定。介抱 (`tend`) のある世界にしてあり、介抱の無い世界は `tend: null` と書く。空腹も同じで、空腹の無い世界は `hunger: null` と書く。身体の状態に空腹の行が出ず、`hunger_at_least` と `satisfy_hunger` は読み込みで断る (D2628)
- `refusal_texts.world_state` には、遊んでいる最中に世界の状態が変わって起きうる集約の断り (拾おうとした品物がもう無い、籠が満員など) の `error_code` を載せる。宣言を作るときの検査や、実装の誤りでしか起きない `error_code` は載せない。断りの文の人のプレースホルダーは `{actor}` だけ
- `built_in_action_perceptions` の文には、人のほかに、行為が扱う物・行き先・話した中身の呼び名を書ける。刺激に変える役が埋める (#2058)
- `action_texts` は組み込みの行為 (`travel`、`speak`、`pick_up` など) ごとに、うまくいったときの要約 `summary`、断られたときの要約 `refused_summary`、していることの文 `ongoing` の 3 つを全部書く。どれかが無いと読み込みで止まる。`refused_summary` は「〜しようとした」のように、済んだとは読めない文にする。断られた行動を済んだこととして記録しないため (D2760)
- `interaction_texts` は操作の種類 (`interact_with_object`、`interact_with_carried_item`、`interact_with_person`、`interact_with_someone_in_the_dark`) ごとに、選んだ操作の文 `chosen` と、していることの文 `ongoing` を全部書く。`chosen` は選んだ操作の名前 (`{how}`) を書く文で、行えたときも断られたときも同じ文が出る。行えたかどうかは、続けて届く `success_text` か断りの文で分かる。操作の行を `action_texts` に書くと、読み込みで止まる (D2760)
- `surroundings_texts` の `people_here`・`down_here`・`dead_here` は `{people}` をちょうど 1 回だけ書く。`{people}` には場所にいる人が 1 人ずつの穴に分かれて `joiner` でつながって入る。`waking` には穴を書けない (#2174)。`scene` は毎ターン渡す場面の文の見出しと決まった言い回し (`heading`、`objects`、`destinations`、`ground_items`、`count_mark`、`pitch_dark`) で、どれも空でない 1 行 (D2241)。同じ場所の獣は `monsters` の見出しの下に、`monster` (`{monster}`・`{health}`・`{doing}`)、死んでいれば `monster_dead` (`{monster}`)、暗くて形しか見えなければ `monster_in_the_dark` (穴なし) の行で出る。獣のいない場所には見出しも出さない (D2420)
- `briefing_headings` は、入るときの案内で導入・前提・地図に付ける見出し。共通の部品では「この世界について」「この世界の前提」「この場所の造り」。3 つは違う見出しにする (#2229)。その人の立場は案内に入れず、Being が【ペルソナ】に出す (D2267)

| 行為 | 書ける呼び名 | 人 |
|---|---|---|
| `travel` | `{destination}` (行き先の場所) | `{actor}` |
| `arrival` | `{origin}` (来た場所) | `{actor}` |
| `whisper` | `{speech}` (話した中身) | `{actor}`、`{target}` (ささやかれた人) |
| `speak` `shout` | `{speech}` (話した中身) | `{actor}` |
| `hand_over` | `{item}` | `{actor}`、`{target}` (受け取る人) |
| `tend` | — | `{actor}`、`{target}` (介抱される人) |
| `pick_up` `drop` `use_item` `hold` `put_away` | `{item}` | `{actor}` |
| `listen` `wait` `search` `cast_ballot` | — | `{actor}` |
| `attack_monster` | `{monster}` (モンスターの呼び名) | `{actor}` |
| `buy_from_shop` `sell_to_shop` | `{item}`、`{count}`、`{gold}` (合計の代金) | `{actor}` |
| `edit_shop_line` | `{item}` | `{actor}` |
| `open_shop` `close_shop` `rewrite_shop_look` `collect_from_shop` | — | `{actor}` |

- 表に無い名前は書けない
- 相手 (`{target}`) のいる `whisper`・`hand_over`・`tend` にだけ、相手が見る文 (`target`) と、知らせの相手で `target` を選ぶ条件を書ける。ほかの行に書けば `DesignFlaw` になる (#2076)
- `tend` の相手は倒れているので、`target` には目が覚めてから気づく文 `noticed_later` だけを書く (`target: { noticed_later: "{actor}が介抱してくれたようだ。" }`)。`clear` などを書けば `DesignFlaw`。書かなければ気づかない (#2076)
- 1 回で複数の相手や品物を渡す `hand_over` は、渡す 1 件ごとに文を作る
- `hand_over` でお金も渡すときは、`gold_label` (共通の部品では `"{amount}G"`) で呼び名にし、品物の後ろに `item_joiner` でつないで `{item}` に入れる。「ミナがパンと10Gをトムに渡した。」(D2224)
- 店の行為の行は、店を出せる場所か作者の店がある世界でだけ求める。店の文には持ち主を書けない (店の持ち主は行為の相手ではないため)。「{actor}が店でパンを3つ買った。」
- `travel` の文は、出ていくところを見た人に届く。着いた先にいた人には `arrival` の文が届く。着いた本人には届けない (#2061)
- 効果 `teleport` で着いたときは `arrival` の文は届かない。着いた先にいた人に見せたいときは、効果に `seen_arriving` を書く (下の「瞬間移動の着いたところの見え方」)
- 話す文は、声の大きさごとに `whisper` (ささやく)、`speak` (ふつう)、`shout` (叫ぶ) に書く。音の大きさは、それぞれの `loudness` を使う。共通の部品は `whisper`、`normal`、`very_loud` にしてある (#2061)

## 瞬間移動の着いたところの見え方

効果 `teleport` には、任意で `seen_arriving` を書ける。書き方は操作の `perceived_as` と同じ知覚の宣言 (目撃の文 `witness`、音 `sound`、`seen_in_dark`、`salience`) で、着いた場所にいた人に届く (D2487)。

```yaml
interactions:
  use_vent:
    display_label: 通気口に潜る
    success_text: 通気口を這って、機関室の通気口から出た。
    perceived_as:
      witness: { clear: "{actor}が通気口に潜り込んだ。", dim: 暗がりで、通気口の蓋が動いた。 }
    effect:
      teleport:
        who: actor
        to: machine_room
        seen_arriving:
          witness: { clear: "{actor}が通気口から這い出してきた。", dim: 通気口のあたりで、何かが這い出してきた。 }
          sound: { loudness: whisper, clear: 金属の擦れる音がした。, muffled: どこかで金属が擦れた。 }
```

- 書かなければ、着いた先には何も届かない。共通の部品に既定の見え方は無い。会議で全員を集める `for_everyone` + `teleport` に書かなければ、「現れた」が全員分出ることは無い。招集は知らせ (`announcement_to`) で書く
- 書ける名前は `{actor}` (瞬間移動した人) と `{destination}` (着いた場所) だけ。相手の文 (`target`)、失敗の文 (`on_failure`)、`witness: unseen` は書けない。書けば `DesignFlaw`。知らせ (`announcement`) はほかの知覚と同じく欄が無い
- `sound` を書かなければ、`perceived_as` と同じく `perception_defaults` の音が警告つきで入る。音を出さないときは `sound: null`
- 見え方は、ふつうの目撃と同じ決まりで届く。明るければ誰か分かる文 (`clear`)、暗ければ人影の文 (`dim`)、真っ暗なら見えない (音は聞こえる)。見えた人には、同じことを伝える音を重ねない (D2268-20)。着いた本人には届かない
- `for_everyone` で何人も移すと、着いた人 1 人ごとに、ほかの知覚と重なっても届く。音は何人来ても 1 つにまとまる。同じ行為をほかに見ていた人 (鐘を鳴らすところを見た人) には、真っ暗だと着いたことは届かない (D2487)
- 倒れている人・死んだ人・去った人が移されたときは、書いてあっても届かない。本人が動いて出てくる姿は嘘になるため (D2487)
- 移動の途中の人を移しても、移動は終わって行き先に着くので、着いた先ではふつうの瞬間移動と同じに見える

## 例: 廃坑の山村の昇降機

今の形式では、籠に乗ることを人の属性 (`aboard`)、籠の在庫 (3)、乗った印の品物 (`lift_berth`) の 3 つで表している。新しい形式では、乗り場の中の籠を区画 (定員 3) にし、操作盤を籠の中からしか届かない物にする。

```yaml
spots:
  lift_landing:
    name: 昇降機の乗り場
    description: 坑道の最も深い所にある昇降機の乗り場。鉄の籠が地上へ続く縦穴に吊られている。
    atmosphere: { lighting: dark, outdoor: false, temperature: cold, ambient_sound: 縦穴を吹き上がる風の音 }

    sections:
      cage:
        name: 昇降機の籠
        capacity: 3
        reachable_objects: [lift_panel]          # 操作盤は籠の中からしか届かない
        access:                                   # SectionAccessDeclaration
          enter_label: 籠に乗り込む
          leave_label: 籠から降りる
          enter_text: 鉄の籠に乗り込んだ。籠が足もとで小さく揺れた。
          leave_text: 籠から降りた。
          entry_condition:
            not: { flag_is_raised: lift_departed }
            failure_text: 籠はもう上がってしまった。
          perceived_as:
            witness: { clear: "{actor}が昇降機の籠に乗り込んだ。" }

    objects:
      lift_panel:
        name: 籠の操作盤
        description: 籠の奥の壁にある操作盤。鍵穴と始動の把手が付いている。
        interactions:
          start_lift:
            display_label: 鍵を差して昇降機を動かす
            precondition:
              all_of:
                - not: { flag_is_raised: lift_departed }
                  failure_text: 籠はもう上がってしまった。昇降機はもう動かなかった。
                - has_item: { who: actor, item_spec: lift_key, count: 1 }
                  failure_text: 鍵穴に合う鍵を持っていなかった。
                - flag_is_raised: generator_running
                  failure_text: 把手を引いても、籠はぴくりとも動かなかった。
              failure_text: 昇降機は動かなかった。
            effect:
              raise_flag: lift_departed
            success_text: 籠が大きく揺れ、ゆっくりと縦穴を上がりはじめた。
            perceived_as:
              witness: { clear: "{actor}が昇降機の操作盤に鍵を差し、把手を引いた。" }
              sound: { loudness: very_loud, clear: 鉄の籠が軋みながら上がっていく音がした。, muffled: 遠くで重い鉄の軋む音がした。 }

outcomes:
  rescued: { name: 救出, announcement: "{each_person}は昇降機で外へ出た。" }
  stranded: { name: 取り残された, announcement: "{each_person}は坑道に取り残された。" }

happenings:
  lift_leaves:                                    # 籠が上がったとき、籠の中の人は救出、ほかは取り残される
    condition: { flag_is_raised: lift_departed, failure_text: 籠はまだ上がっていなかった。 }
    once: true
    effect:
      sequence:
        - for_everyone:
            people: { where: { is_in_section: { who: each_person, section: cage } } }
            effect: { set_outcome: { who: each_person, outcome: rescued } }
        - for_everyone:
            people: { where: { not: { is_in_section: { who: each_person, section: cage } } } }
            effect: { set_outcome: { who: each_person, outcome: stranded } }
```

ハルには「ハルは昇降機で外へ出た。」、籠の外のゲンには「ゲンは坑道に取り残された。」だけが届く。籠が上がる様子をほかの人に伝えるなら、`lift_leaves` の `notice` に書く (D2203)。

時間帯の知らせは、`audience` で届く相手を選ぶ。屋外かを問う条件は無いので、屋外の場所を並べて書く。移動中の人はどの場所にもいないので、並べた場所では選ばれない。空の様子を書いた知らせは屋外の場所にいる人に、鐘のように屋内でも聞こえる知らせは書かずに起きている全員へ届ける (D2203)。

```yaml
time:
  day_night:
    ticks_per_day: 48
    starts_at: 0
    phases:
      morning:
        begins_at: 12
        dark: false
        announcement: 空が白み、朝になった。
        audience:                                 # v2 の屋外の場所すべて
          where:
            any_of:
              - is_at_spot: { who: each_person, spot: north_shaft_head }
              - is_at_spot: { who: each_person, spot: snow_pass }
              - is_at_spot: { who: each_person, spot: village_square }
              - is_at_spot: { who: each_person, spot: well }
              - is_at_spot: { who: each_person, spot: south_adit_mouth }
      dusk: { begins_at: 30, dark: false, announcement: 鐘が鳴り、夕刻を告げた。 }   # v2 には無い段階。audience は defaults の everyone_awake
```

## 例: 獣を出来事に置き換える

#2422 より前の廃坑の山村では、北の坑道で物音が積もると「坑道の獣」が現れるのを、出来事で書いていた。いまは獣の種類と湧き (下の「例: 坑道の獣」) に置き換えた (D2422)。出来事で毎 tick 痛手を与える書き方の例として残す。

```yaml
happenings:
  beast_north_attacks:
    condition:
      all_of:
        - flag_is_raised: beast_north_awake
        - people_count_at_least:
            people: { where: { is_at_spot: { who: each_person, spot: north_tunnel } } }
            count: 1
      failure_text: 北の坑道は静かだった。
    once: false
    effect:
      for_everyone:
        people: { where: { is_at_spot: { who: each_person, spot: north_tunnel } } }
        effect: { damage: { who: each_person, amount: 8 } }
    notice:
      sound_from: { spot: north_tunnel, sound: { loudness: very_loud, clear: 暗がりから何かが唸り、飛びかかってきた。, muffled: 坑道の奥で獣のような唸り声がした。 } }
```

## 例: 坑道の獣

種類 (`monster_kinds`) には性格の値だけを書き、どう動くか (休む、調べに行く、追う、帰る) はコードが持つ。ねぐらと縄張りは、湧き (`monster_spawns`) に書く。同じ種類でも、湧く場所ごとに違うため。

```yaml
monster_kinds:
  mine_beast:
    name: 坑道の獣
    description: 坑道の闇に棲みついた、熊ほどの大きさの獣。
    max_hp: 60
    attack: { damage: 15, every: 1 }             # 毎 tick、1 人に 15 の痛手
    senses: { sees_in_dark: true, hears_from: loud }
    temperament: hostile
    flees_below: never
    gives_up_after: 4                            # 調べに行く・探すを 4 tick でやめて、ねぐらへ帰る
monster_spawns:
  north_beast: { kind: mine_beast, count: 1, home: north_shaft, territory: [north_shaft, middle_fork] }
```

- ねぐらが縄張りに無い、縄張りが空、縄張りの場所・湧きの種類・落とす物の品物の種類が宣言に無い、縄張りの場所がねぐらと縄張りの中の通路で行き来できない、は `DesignFlaw`。例では北の坑道と中層の分岐をつなぐ通路が要る
- 爪で血が流れる獣は `attack: { damage: 15, every: 1, add_status_effect: { status_effect: bleeding, ticks: 6, chance: 0.4 } }` と書き、`bleeding` を `status_effects` に宣言する (D2651)
- 湧きに `present_while: { time_of_day_is: night }` と書けば夜のあいだだけ、`present_while: { not: { flag_is_raised: high_tide } }` と書けば満潮でないあいだだけ、その獣が世界にいる。確かめるのは時間が進むときだけなので、出来事や行為で旗が変われば、次の tick に湧く・消える (D2602)
- `monster_killed` は、その湧きの個体が一度でも倒されれば、別の個体が湧き直しても真のまま。「今夜の獣を倒したか」は表せない

## 例: 登場人物

1 人の登場人物に、性質の違う 3 つを分けて書く (D2222)。

- 世界に渡す部分 (`appearance`、`spawn_spot` など)。読み込む側が `CharacterDeclaration` にする
- この世界での立場 (`known_facts`) と本人の目的 (`objective`)。登場人物の直下に書く。読み込む側は世界の宣言に入れず、人ごとに入るときに渡す文 `CharacterBriefing` にして `LoadedScenario.briefings` に返す。立場は入るときの取り決め (`EnvironmentEntry.known_facts`) で、目的は課された目的 (`EnvironmentEntry.imposed_goal`) で Being に渡す。Being は立場を【ペルソナ】に出す (D2267)
- Being に渡す人柄 (`being:`)。鍵は人柄の型 (`Persona`) の欄の名前 (`name`、`first_person`、`speech`、`traits`、`values`、`fears`、`background`) と同じ。読み込む側は世界の宣言に入れず、`LoadedScenario.beings` に返す。世界をまたいで持ち越すものだけを書く。この世界でしか通じないこと (金庫の番号など) と、ほかの登場人物やこの世界の場所に触れる文は `known_facts` に書く

`knows_at_start` は最初から知っている人、`known_facts` は最初から知っている事柄。全員に同じ導入と前提は `introduction` だけに書き、人ごとには書かない。

```yaml
characters:
  gen:
    appearance: 煤けた坑夫の上着を着た初老の男
    spawn_spot: south_adit_mouth
    initial_groups: [team_south]
    knows_at_start: [sayo]
    known_facts: |-
      この鉱山で働いていた。家族のサヨと村に戻ってきた。
      働いていた頃に、事務所の金庫の番号は 1907 だと覚えた。昇降機を動かす起動鍵も、その金庫にしまわれていた。
      坑道では、カナリアが鳴きやむのはガスの前兆だと教わった。
    objective: サヨと二人そろって、坑道の奥の昇降機で外へ出る。
    being:
      name: ゲン
      first_person: 俺
      speech: ぶっきらぼうな常体
      traits: [口数は少ないが、坑道の空気には敏い]
      background: 元鉱夫。
```

## 例: 市場町の店

広場は人が店を出せる場所にする。グスタフの露店は作者が持ち主の店で、パンを尽きないだけ売り、薬草を尽きないお金で買い取る。トムは初めに 30G を持ち、自分の店を開く (D2224)。

```yaml
spots:
  plaza:
    name: 広場
    description: 市場町の真ん中の石畳の広場。
    atmosphere: { lighting: bright, outdoor: true }
    allows_shops: true
  mine_depths:
    name: 坑道の奥
    description: ...                              # allows_shops を書かないので、店を出せない

characters:
  tom:
    appearance: 煤けた上着の男
    spawn_spot: plaza
    initial_items: [bread, bread, bread]
    initial_gold: 30

shops:
  gustav_stall:
    spot: plaza
    keeper_name: グスタフ
    look: 古い荷車を据えた露店
    selling:
      bread: { count: unlimited, unit_price: 12, note: 昨日焼いた固いパン }
    buying:
      herb: { count: unlimited, unit_price: 5 }
    gold: unlimited

shop_texts:                                       # ふつうは共通の部品から取り込む
  person_shop_label: "{owner}の店"
  scenario_shop_label: "{keeper}の店"
  closed_mark: 閉まっている
  sold_out_mark: 売り切れ
  filled_mark: 買い取り終了
  sold_notice: 店で{item}が{count}つ売れ、{gold}が入った。
  bought_notice: 店が{item}を{count}つ買い取り、{gold}を払った。
  ran_out_notice: 店の{item}が{count}つ駄目になった。{ended_text}
```

場面には「グスタフの店: 古い荷車を据えた露店」と、その品目が出る。トムが開いた店は、トムを知る人には「トムの店: 焼きたてのパンが並ぶ小さな露店」、知らない人には「煤けた上着の男の店: ……」と出る。

## 決めたこと (#2052)

1. 条件と効果の節は、種類を鍵にした地図で書く (`kind:` の欄は使わない)。短く書けて、人と LLM が読みやすいため
2. 1 つのシナリオは 1 ファイル。共通の部品だけを `includes:` で取り込む
3. 名前は地図の鍵に書く (`id:` の欄は使わない)
4. `includes:` は、地図を鍵ごとに重ね、シナリオに書いた鍵だけを置き換える
5. Being に渡す人柄は、登場人物の `being:` の中に書く

## 決めたこと (#2057)

1. 書かなかった欄の既定は、共通の部品の `defaults:` に宣言の種類ごとに書く。「無い」を表す型は `null`
2. `PassageDeclaration` の `states` と `ItemSpecDeclaration` の `hands_needed` は型の既定を外し、`defaults:` で埋める
3. 出来事を読む条件は `HappeningId` を、集団の決定を始める効果は決定と `voters` / `choices` を持つ。自分を読む出来事 (5 tick ごとに襲う) と、決まらなければもう一度投票する決定を書けるようにするため
4. 登場人物の `being:` は世界の宣言に入れず、地図のまま `LoadedScenario.beings` に返す。地図でなければ `DesignFlaw`
5. 誤りの場所に、どのファイルに書いたかを持たせ、誤りの文にもファイルの名前を出す。シナリオを作る LLM が、どこを直せばよいかを分かるようにするため
6. `time` の `day_night` と `weather` は、「無い」ことも `null` で書かせる。欄が無ければ `DesignFlaw`

## 決めたこと (#2222)

1. 人柄 (`being:`) は `Persona` の欄ごとに書く。この世界での立場 (`known_facts`) と本人の目的 (`objective`) は `being:` の外、登場人物の直下に書く
2. `known_facts` と `objective` は世界の宣言に入れず、`LoadedScenario.briefings` に返す
3. `introduction.objective` を `introduction.premises` に改める。中身は目的ではなく、全員に同じ世界の前提。目的の箇条は書かず、各人の `objective` に書く

## 決めたこと (#2224)

1. 人が店を出せる場所は、場所の `allows_shops` に書く。書かなければ出せない
2. 作者が持ち主の店は、一番上の `shops:` に書く。在庫とお金は数か `unlimited`
3. 初めの所持金は、登場人物の `initial_gold` に書く。書かなければ 0
4. 店の呼び名と、持ち主への知らせの文は `shop_texts:` に書く。共通の部品に既定を置く

## 決めたこと (#2040 遠くの風景)

1. 場所の遠景は、作者が `distant_views` に文で書く。座標・方角・目立ち方から計算しない
2. 条件 (`when`) は、物の見え方 (`looks`) と同じく、世界の状態だけで決まるものに限る。行う人・相手・引数・偶然を読むと `DesignFlaw`。夜や霧で見えなくするのも、作者が時間帯や天候の条件で書く
3. 条件の満たされた文を、書いた順に全部出す (物の見え方のように 1 つに絞らない)。1 つも無ければ【現在地と周囲】に「遠くに見えるもの:」の節を出さない
4. 見る人が真っ暗でなければ (明るい・薄暗い・暗い) 遠景を全部出す。真っ暗なときは、`seen_in_dark: true` の遠景 (夜の火の手、灯台の光) だけを出す。物の `appearance.seen_in_dark` と同じ考え方。出す遠景が無ければ節ごと出さない
5. 欄の書き間違い (知らない欄、空の文、真偽でない印、宣言に無い名前) は読み込みで止まる (D2040-2)

```yaml
spots:
  mountain_path:
    distant_views:
      - { text: 谷の向こうに村の屋根が見える }
      - { when: { flag_is_raised: village_on_fire }, text: 村の方角に火の手が上がっている, seen_in_dark: true }
```

## 決めたこと (#2418)

1. 獣の種類は `monster_kinds`、湧きは `monster_spawns` に書く。湧きの欄 `kind` は種類の名前を指す
2. 聞き取る音 `hears_from` は、数ではなく音の大きさの名前で書く。数は `rules.hearing.loudness` にある (D2418)
3. 逃げない獣は `flees_below: never` と書く

## 決めたこと (#2227)

1. 登場人物の `being:`、`known_facts` は必須。書き忘れは `DesignFlaw`。`objective` は #2293 で任意にした (D2293)
2. `being:` の中で必須なのは `name` だけ。ほかの登場人物や、この世界の場所に触れる文は `being:` に書かず、`known_facts` に書く。`traits`、`values`、`fears` は文の一覧で書く。空白だけの文は `DesignFlaw`
3. 読み込む側は `Persona` を作らず、欄ごとに確かめた地図を `LoadedScenario.beings` に返す。`Persona` を作るのは Being を用意する側
