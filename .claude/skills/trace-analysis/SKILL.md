---
name: trace-analysis
description: 新しい世界 (game_world) の実験 run 1 本を読み、どんな run だったか、転機、面白かった所、直したい所を AI が書いて、analysis.html に入れる。`/trace-analysis <run_dir>` で起動。別の run を渡すと数も並べる。数字だけ見たいときは、scripts/build_run_analysis.py だけでよい。
---

# run を読んで、分析の文を書く

```
/trace-analysis var/runs/<run_id>
/trace-analysis var/runs/<run_id> var/runs/<比べる run_id>
```

数字と表は `scripts/build_run_analysis.py` が作る。このスキルでは、AI が 5 つの欄 (どんな run だったか、転機、面白かった所、世界の側の直したい所、エージェントの側の直したい所) を書く。新しく run は回さない。古い世界の run は読めない。

## 1. 記録を確かめる

```bash
uv run python scripts/check_prompt_dataset.py --run-dir <run_dir>
uv run python scripts/build_run_analysis.py <run_dir>
```

検査が欠けを挙げたら、何が無いかを控える。欠けていても分析はできる。無いものは「記録に無い」と書く。過去の run には、次の記録が無いことがある。

- `turn_results.jsonl` が無い: 手が行えたかどうかの数は出せない。本人に出た「いまできなかった」の文から数えたなら、そう書く
- `observations.jsonl` が無い: 同じ出来事が、人ごとの文の違いで何行も並ぶ。1 つの出来事と数え直して読む

## 2. 材料を全部読む

```bash
uv run python scripts/build_run_analysis.py <run_dir> --material <作業用の場所>/material.txt
```

- 1 人で最初から最後まで読む。サブエージェントに分けない。前半の手が後半の投票を動かすような筋は、分けると見えなくなる
- 30 巡りの run で 6 万字ほど。途中で切れたら、続きを読む。読んでいない所を残して書かない
- `[te12]` は手、`[kaki3]` は書き起こした記憶の番号。引用に使う
- `E12` は出来事の番号。文は最初の 1 度だけ出て、同じことを知ったほかの手には番号だけが出る

## 3. 書く

次の形の JSON を `<run_dir>/analysis.written.json` に書く。書くことの無い欄は `[]` にする。

```json
{
  "overview": [{"title": "…", "confirmed": "…", "quotes": [{"hand": "te12", "words": "…"}]}],
  "turning_points": [],
  "interesting": [{"title": "…", "confirmed": "…", "guess": "…", "quotes": [{"hand": "te47", "words": "…"}]}],
  "world_to_fix": [{"title": "…", "confirmed": "…", "proposal": "…", "quotes": [{"hand": "te115", "words": "…"}]}],
  "agents_to_fix": []
}
```

| 欄 | 書くこと | 数 |
|---|---|---|
| `overview` | 何の場面で、だれが何をして、どう終わったか。読む人は run もシナリオも知らない | 1 |
| `turning_points` | その前と後で、流れが変わった所。何巡り目かを題に入れる | 2〜4 |
| `interesting` | 1 度きりの出来事、心の声と行動の食い違い、ほかの人の行動を変えた発言、昔の記憶が効いた手 | 3〜5 |
| `world_to_fix` | 世界の側。文が分かりにくい、選べると見せて選べない、起きたことが本人に伝わらない | 多くて 5 |
| `agents_to_fix` | エージェントの側。同じ失敗のくり返し、記憶やメモの間違い、人柄のずれ | 多くて 5 |

数は目安。埋めるために弱いものを足さない。

書くときの決まり:

- **確かめたことと推測を分ける。** `confirmed` には、記録で確かめたことだけを書く。理由の見立てや、書いていない気持ちは `guess` に書く
- **元の手を付ける。** 1 つごとに、`quotes` を 1 つ以上付ける。`words` は記録の文をそのまま、何のことか分かる長さで写す。1 文字や数字だけの引用は断られる。画面では、だれの何巡り目の手かと、心の声、発言、メモなどのどれかが自動で付き、手へ飛べる
- **数字の前に、母集団を確かめる。** 「2 回断られた」ではなく「襲おうとした 5 回のうち 2 回」と書く。機会が無かったのなら、0 回ではなく「機会が無かった」と書く
- **記録に無いことは「記録に無い」と書く。** シナリオの知識や、よくある話で補わない
- **直したい所は、まずどちらの側かを決める。** 断られた手は、そのときの【選べる操作】に出ていたかを見る。プロンプトの全文を探さず、【選べる操作】の節だけを見る。同じ名前は、場所の説明や出来事の文にも出る。出ていて断られたなら世界の側、出ていないものを選んだならエージェントの側。1 度だけのことは、そう書く
- 直し方の案 (`proposal`) は、ほかのシナリオでも通る決まりで書く。直さないほうがよければ、そう書く
- 人の名前と、その人が見えていたことを取り違えない。本人が知らないことは、本人の判断の理由にしない
- 短い文で、普通の日本語で書く。道具や欄の名前 (`interact` など) は、読む人に要るときだけ出す

## 4. 元の記録で確かめ直す

材料は要約なので、書いたあとに、強い言い切り (「だれも」「全部」「1 度も」) と数字を、1 つずつ `prompt_dataset/calls.jsonl` で確かめる。手ごとのプロンプトの全文は、次で出る。

```bash
uv run python - <<'EOF'
from pathlib import Path
from ai_rpg_world.experiment.infrastructure.run_analysis import analyze_run
hands = {hand.anchor: hand for hand in analyze_run(Path("<run_dir>")).hands}
print(hands["te12"].user_text)
EOF
```

確かめられなければ、`guess` に移すか、消す。

## 5. 画面に入れる

```bash
uv run python scripts/build_run_analysis.py <run_dir> --written <run_dir>/analysis.written.json
```

比べる run があれば `--compare-with <別の run_dir>` を足す。引用がその手の記録に無いか、欄の形が違えば、どこが違うかを出して止まり、画面は変わらない。引用を直す。引用を外して通さない。

道具が見るのは、引用が記録にあることだけ。`confirmed` の文が引用のとおりかは、書いた人が確かめる。

できたら、画面の場所と、直したい所のうち重いものを 1〜3 個、返事に書く。

## 公開

頼まれたときだけ。HTML にはプロンプトの全文が入る。頼まれたら、公開の範囲を確かめてから gist などに上げる。
