# 世界の現在の構成

古い世界のコード (`src/ai_rpg_world/` の `domain`、`application`、`infrastructure`、`presentation`) は、すべて消した (#2668、#2747)。いまのコードは、`game_world`、`being`、`play_session`、`experiment`、`eventing`、`persistence` の 6 つのパッケージだけ。

- 新しい世界の設計は [環境のモデル](../environment_model/design/README.md) を読む
- 何をどの順で消したか、消したものの戻し方は [古い側のコードを消すときの一覧](../environment_model/inventory/i_old_side_removal.md) にある

## 履歴文書の読み方

旧計画と試験監査は、当時の判断・呼出元・検証件数を残している。本文中の「現在」「本番」やコード例は、記録当時の説明として読む。そこに出てくるパスやクラスは、いまのコードには無い。

削除の根拠は [設計判断の個別ファイル](../design_decisions/) と [検証記録](../quality_checks/) にある。過去の削除 PR の検証記録も、その PR 時点の事実として扱う。
