# trace.jsonl の形式

`make experiment` の run は、`OUT/trace.jsonl` に run の始まりと終わり、書き起こしの呼び出しを残す。エージェントに見せたプロンプト、選んだ行動、行動の結果、届いた観測は `prompt_dataset/` にあり、trace には入らない。

## ファイル形式

JSON Lines。1 行が 1 つの記録。

```jsonl
{"seq": 1, "timestamp": "2026-12-24T02:14:20+00:00", "kind": "run_start", "tick": null, "player_id": null, "payload": {"scenario": "...", "max_world_ticks": 20, "llm_client": "stub"}}
{"seq": 2, "timestamp": "2026-12-24T02:14:33+00:00", "kind": "run_end", "tick": null, "player_id": null, "payload": {"outcome": "ROUND_LIMIT_REACHED", "last_tick": 20, "finished_turns": 80}}
```

| 欄 | 型 | 中身 |
|---|---|---|
| `seq` | int | 記録の順番。1 から増える |
| `timestamp` | str (ISO 8601) | 記録した時刻 (UTC) |
| `kind` | str | 記録の種類 (下表) |
| `tick` | int \| null | 新しい世界の記録では使わず、null |
| `player_id` | int \| null | 新しい世界の記録では使わず、null |
| `payload` | dict | 種類ごとの中身 |

## 記録の種類

| kind | いつ | payload |
|---|---|---|
| `run_start` | run を始めたとき | 解決した設定 (profile、シナリオ、巡りの上限、LLM と記憶の設定、乱数の種) |
| `game_world.aux_llm_call` | いきさつやエピソードを書き起こす LLM を呼んだとき。実 LLM の run だけ | `call`: 呼び出しの種類、トークン、費用など |
| `run_end` | run を終えたとき | 結末、最後の tick、終えたターンの数、断られた行動、選べない選択、環境を離れたときの記憶の書き起こし、記録できた数とできなかった数など。`report.md` はこれを読んで書く |
| `run_end` | run が例外で止まったとき | `world`、`outcome` (`"ERROR"`)、`error` (例外の repr。秘密の値は伏せる) |

行動を選ぶ呼び出しの費用とトークンは、`prompt_dataset/calls.jsonl` の `metrics` にある。
