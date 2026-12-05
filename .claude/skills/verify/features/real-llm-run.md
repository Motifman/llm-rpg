# 実 LLM の短い run

本物の LLM (OpenRouter 経由) でエージェントを動かします。スタブは毎ターン「ふむ」と言うだけなので、移動・拾う・使う・メモを書く・エピソードを呼び出すといった選択と、その結果は、実 LLM の run でしか確かめられません。お金がかかるので、巡りを短くし、1 本ごとに承認を取ります。

## Sub-features

- `real-choose`: エージェントが、プロンプトを読んで話す以外の行動を選ぶ
- `real-effect`: 選んだ行動の結果が、世界の状態と次の巡りのプロンプトに出る
- `real-memo`: ツールの `memo` 欄に書いたことが、次の巡りの【メモ】に出る

## How to get to it (user POV)

- `with-openrouter-key make experiment EXPERIMENT_PROFILE=game_world_mine_v2_v41_thinking_capped MAX_WORLD_TICKS=<短く> OUT=...`

## Driving it with verify

Preconditions:

- ユーザーが、この 1 本を回すことを承認している。何を測るか、巡りの数、profile を伝えてある
- `git pull` 済みで、`$V doctor game_world_mine_v2_v41_thinking_capped` が `doctor: OK` (キーのラッパーが見つかる)
- `docs/llm_provider_selection.md` の手順で、profile の provider が `tool_choice=required` を今も通すことを、前回の確認から日が空いていれば確かめてある

- **回す。** `$V run --real real-<題> game_world_mine_v2_v41_thinking_capped MAX_WORLD_TICKS=3` を打つ。Windows 側で 1Password の承認の画面が出たら、ユーザーが承認する。最後に `exit=0` が出る。
- **選んだ行動を見る。** `$V inspect real-<題> summary` を打つ。`choose_action -> travel_to`、`pickup_item` など、`speak` 以外の行動が並ぶ。`report.md` の `discarded choices` と `memory writing failures` も見る。
- **結果を対にする。** 移動を選んだ人について、`$V inspect real-<題> world whereabouts` で居場所が変わったこと、次の巡りの `prompt --who <名前>` の `現在地:` が変わったことを確かめる。
- **メモを見る。** `summary` で `memo` 欄に何か書いた呼び出しを探し、その人の次のプロンプトの【メモ】に、その文が件数とともに出ることを確かめる。

## Gotchas

- 承認なしで回さない。1 本の承認は次の 1 本の承認ではない
- エージェントが狙った行動を選ぶとは限らない。選ばれなかったときは「選ばれなかった」と報告し、確かめたことにしない。プロンプトで行動を誘導して通さない
- 送り直し (`attempt_index` が 1 以上の呼び出し) を数えずに「ターンを失った」と言わない
- provider は予告なく変わる。429 や `tool_choice` の拒否で止まったら、コードの不具合と決めつけずに `docs/llm_provider_selection.md` を見る
- キーを確かめるときは文字数だけを出す。値を出力やファイルに残さない
