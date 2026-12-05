# エージェントに見えるもの

各エージェントは、巡りごとに、自分に届いたプロンプト (システムプロンプトと、節に分かれた user プロンプト) と、ツールの一覧を受け取って 1 手を選びます。プロンプトの文面・節・選べる操作・ツールを変えたときは、ここで本物の文面を読んで確かめます。

## Sub-features

- `view-sections`: user プロンプトに【知っている人】【直近の出来事】【思い出せる出来事】【メモ】【現在地と周囲】【選べる操作】が出る
- `view-memo-counts`: 【メモ】に、種類ごとの件数と上限 (`やること (0/5 件)`、`分かったこと (0/20 件)`、`人について (0/5 件)`) が出る
- `view-scene`: 【現在地と周囲】に、現在地・雰囲気・天候・時刻・接続先・同じ場所の人・所持品・身体の状態が出る
- `view-choices`: 【選べる操作】に、その場で物や人に対してできる操作が出る
- `view-heard-speech`: 同じ場所の人の発言が、次の巡りの【直近の出来事】に「〇〇が「…」と言った。」として届く
- `view-own-action`: 自分の行動が、【直近の出来事】に `[行動]` と呼び出しの形で残る
- `view-toolset`: ツールの一覧と各ツールの引数 (`memo`・`inner_thought` を含む)

## How to get to it (user POV)

- run 後の `OUT/prompt_dataset/calls.jsonl` (user プロンプト)、`system_prompts.jsonl` (システムプロンプト)、`toolsets.jsonl` (ツール)
- 古い世界では `OUT/prompt.html` でも読める

## Driving it with verify

Preconditions:

- [新しい世界の run](./game-world-run.md) の手順で `gw-run` を回してある (`smoke_stub_game_world`、3 巡り)

- **最初のプロンプトを読む。** `$V inspect gw-run prompt --who ミオ --index 0` を打つ。【知っている人】に `- ハル`、【直近の出来事】に `（直近の出来事はありません）`、【メモ】に `やること (0/5 件):`、【現在地と周囲】に `現在地: 北の竪坑口` と `同じ場所にいるプレイヤー:` の下の `"ハル"` が出る。
- **発言が届くことを確かめる。** `$V inspect gw-run prompt --who ミオ --index 1` を打つ。【直近の出来事】に `[行動] あなたは言った: 「ふむ」` と `ハルが「ふむ」と言った。` の両方が出る。対になる行動は、`summary` の `tick=0 ... ハル choose_action -> speak` の行。
- **件数で見る。** `$V inspect gw-run grep-prompt 'ハルが「ふむ」と言った。'` を打つ。0 件より多ければ終了コード 0。
- **選べる操作を見る。** `$V inspect gw-run prompt --who ミオ --index 1 | sed -n '/【選べる操作】/,$p'` を打つ。`"カンテラ": "油を足して灯す"` と、`"ハル"` に対する操作が出る。
- **ツールを見る。** `uv run python -c 'import json; [print(json.loads(l)["tool_names"]) for l in open("var/verify/gw-run/prompt_dataset/toolsets.jsonl")]'` を打つ。`travel_to`、`speak`、`pickup_item`、`episode_recall` などが並ぶ。

## Gotchas

- メモは独立したツールではない。各ツールの引数の `memo` 欄として渡る。ツール名の一覧に memo が無いことは、メモが使えない証拠にならない。`toolsets.jsonl` の `tools[].function.parameters.properties` を見る
- calls の user メッセージは本文、system メッセージは `content_ref` (sha256) だけを持つ。システムプロンプトの本文は `system_prompts.jsonl` にある
- `--index` は、その人の呼び出しの何番目かを指す。巡りの番号ではない。巡りは出力の 1 行目の `tick=` で確かめる
- 人の並びや名前を知っているかは、シナリオと巡りによって変わる。名前を知らない相手は、名前ではなく見た目で出る。手順の名前 (ハル・ミオ) は `mine_village_v2.yaml` の今の配役に合わせてある
- プロンプトに出したツールの名前は、そのツールがこの世界で使えるときだけ出る (`ToolExposure.is_exposed`)。名前が出ないときは、まずツールの一覧に入っているかを見る
