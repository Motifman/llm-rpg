# 世界の現在の構成

2026-10-27、Issue #1862・#1893の旧タイル実装の削除を反映した構成案内。
モンスター個体の旧座標・物体IDに関する記述は、[PR #1907](https://github.com/Motifman/llm-rpg/pull/1907)の反映後を対象とする。
[旧実装計画](spot_graph_world_implementation_plan.md)は移行前の検討記録であり、
そこにあるタイルマップとスポットグラフの並存構成は現在の構成ではない。

ここに書いてあるのは古い世界の部品で、消している途中 ([#2668](https://github.com/Motifman/llm-rpg/issues/2668))。組み立てて回す `create_world_runtime` はもう無い。
新しい世界は [環境のモデル](../environment_model/design/) を読む。

## 実装をたどる入口

パスはこの文書からの相対リンク。識別子はコード上の名前を使う。

スポットのつながり、移動、作用、音、結末を決めるコードは、#2668 で消した。[`domain/world_graph/`](../../src/ai_rpg_world/domain/world_graph/) に残るのは、SNS の保存先が読み込む値と型だけ。

旧 `WorldQueryService` やタイル向けの `DefaultCurrentStateFormatter` は削除済み。
観測の配信先と文を決めるコード、発言と出会いの記録、時間を進める処理 (移動・天候・昼夜・出現・死の猶予)、シナリオの JSON とそれを読む `ScenarioLoader` は、#2668 で消した。

## 削除した実装と残る領域

| 領域 | 削除済み | 残るもの |
| --- | --- | --- |
| 世界と移動 | 物理マップ集約、タイル・物体・仕掛け、タイル移動・経路探索、旧シミュレーション | SNS の保存先が読み込む `domain/world_graph` の物・操作の宣言の型と、`world` の天候・時刻・施設割当・座標などの共有の値 |
| 戦闘と技能 | HitBox集約・衝突判定と専用保存先、タイルの技能実行、スキル定義の旧形・速度・命中パターン・追加効果 | `domain` の状態異常・能力補正、スキルの定義・装備・進行・消費。攻撃の処理は消した (#2668) |
| モンスターと追跡 | タイル専用の行動調整・受け手、`domain/pursuit`と旧追跡状態、個体の旧座標・初期座標・世界物体IDとその採番・検索 | `domain` の `MonsterAggregate`。出現・行動・反応・群れ・攻撃の処理は消した (#2668) |
| プレイヤーの移動 | タイルの座標・経路・目的地を持つ`PlayerNavigationState` | `domain` の`PlayerSpotNavigationState`と、現在地の`SpotId`。移動を進める処理は消した (#2668) |
| 採取と会話 | 物理マップ上の採集実行、NPC会話の木と専用保存先 | 無い。スポットの作用と音の伝播は消した (#2668) |
| 経済・社会 | タイル由来のクエスト購読、ショップ・クエストの物理マップ依存 | SNS。ギルド・クエスト・ショップは `domain` の集約だけが残る。取引は消した (#2668) |
| 保存 | 物理マップ・HitBox・NPC会話の専用保存先と接続 | SQLiteの過去migrationと表、SNSの保存先 |

発火元のない旧`SpotWeatherChangedEvent`と専用の登録・配信・整形は削除済み。
`Coordinate` が残っていても、タイルマップの本体が残っていることを意味しない。
モンスター個体の座標項目を外しても、餌場の記憶・旧行動状態・出現点などの別用途に使う共有の値は残る。
モンスター撃破時の報酬の扱いは [Issue #1863](https://github.com/Motifman/llm-rpg/issues/1863) の範囲。

現在状態DTOの旧タイル用項目と専用型、利用側のない接続・天候・モンスター設定の補助型、
モンスター集約の旧タイル用メソッドは、#1882〜#1884で整理済み。
ゲート由来の未使用の通行条件と保存先、利用側のない戦闘例外は、
#1886・#1887で整理済み。現在状態の問い合わせも、効果のない移動先取得指定を持たない。
Beingの記憶・イベント基盤の設計変更やSQLiteの過去の表の削除も、この整理の対象外。

## 保存済みデータの読み込み

古い世界の状態を読み書きするコードは消した (#2668)。古い snapshot と、スキル・モンスター・取引などの SQLite の行は、もう読めない。
SQLite の過去の migration と表の定義 (`game_write_sqlite_schema.py`) は、SNS の保存先が同じファイルを使うので残っている。

## 履歴文書の読み方

旧計画と試験監査は、当時の判断・呼出元・検証件数を残している。
先頭に退役・部分失効の案内がある文書では、本文中の「現在」「本番」やコード例は
記録当時の説明として読む。現在の実装や検証件数を保証するものではない。

削除の根拠・保持する契約は[設計判断の個別ファイル](../design_decisions/)と
[検証記録](../quality_checks/)にある。過去の削除PRの検証記録も、そのPR時点の事実として扱う。
削除後の不在保証は、たとえば[タイルマップ](../../tests/architecture/test_tile_map_elimination.py)、
[物理マップ保存先](../../tests/architecture/test_physical_map_repository_elimination.py)、
[当たり判定](../../tests/architecture/test_hitbox_removal.py)、
[NPC会話](../../tests/architecture/test_npc_dialogue_elimination.py)の構造試験を参照する。
追加の不在保証は[旧移動・追跡](../../tests/architecture/test_legacy_navigation_pursuit_removed.py)、
[スキルの旧当たり判定](../../tests/architecture/test_legacy_skill_hit_values_removed.py)、
[旧天候と未使用型](../../tests/architecture/test_unused_domain_types_weather_event_removed.py)、
[意味記憶の宣言](../../tests/architecture/test_semantic_memory_kind_removed.py)を参照する。
