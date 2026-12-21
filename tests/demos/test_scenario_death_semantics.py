"""死の扱いをシナリオが選べることを保証する。

## なぜ engine 固定ではいけないか

無人島のような世界では「倒れた仲間に駆けつけて助け起こす」が成立してほしい。
秘匿役職の世界では、殺しは静かに起き、死は確定し、死体だけが残ってほしい。
**同じ engine に両方が要る。**

実 run (station_drill 001-005) で、engine 固定の挙動が秘匿役職を壊していた。

- 倒れた瞬間に**全員へ**「遠くで誰かが倒れた気配がした」が届く
  → 死体を見つける意味も通報する意味も無くなる
- 被害者に匿名の通知を出した直後、**加害者名が届く**
  → 匿名にした意味が消える
- 30 tick の猶予が切れるまで生存扱い
  → 同数の判定に届かず、短い run では決着しない

## 過去の判断は捨てず、条件付きにする

- #848「倒れているだけの相手は蘇生できるので生存として数える」
- #873「会議は救命猶予より必ず短い」

どちらも**蘇生のある世界での判断**として残る。`grace_ticks=0` の世界では
救命の余地そのものが無いので、意味を持たない。当時の判断が誤っていたのでは
なく、秘匿役職を想定していなかっただけ。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_rpg_world.domain.player.value_object.player_id import PlayerId

_SCENARIOS = Path(__file__).resolve().parents[2] / "data" / "scenarios"
_DRILL = _SCENARIOS / "station_drill.json"

_MORI, _SENA, _KUZE, _AOI = (PlayerId(i) for i in (1, 2, 3, 4))


class TestValidation:
    """書き間違いを読み込み時に落とす。"""

    def _scenario(self, tmp_path, death):
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        raw["death"] = death
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        return path

    def test_a_negative_grace_is_rejected(self, tmp_path) -> None:
        """負の猶予は拒否する。0 は許す (即死の世界)。"""
        from ai_rpg_world.infrastructure.scenario.scenario_loader import (
            ScenarioLoader,
            ScenarioLoadError,
        )

        with pytest.raises(ScenarioLoadError):
            ScenarioLoader().load_from_file(self._scenario(tmp_path, {"grace_ticks": -1}))

    def test_zero_is_allowed(self, tmp_path) -> None:
        """0 は正当な宣言。

        「書き忘れ」と区別するため、既定は None で持っている。0 を弾くと
        即死の世界が書けない。
        """
        from ai_rpg_world.infrastructure.scenario.scenario_loader import ScenarioLoader

        result = ScenarioLoader().load_from_file(self._scenario(tmp_path, {"grace_ticks": 0}))

        assert result.death_semantics.grace_ticks == 0

    def test_a_non_boolean_flag_is_rejected(self, tmp_path) -> None:
        """真偽値でない値は拒否する。"""
        from ai_rpg_world.infrastructure.scenario.scenario_loader import (
            ScenarioLoader,
            ScenarioLoadError,
        )

        with pytest.raises(ScenarioLoadError):
            ScenarioLoader().load_from_file(self._scenario(tmp_path, {"announce_globally": "no"}))


class TestTheDeclarationReachesTheStructuredSideToo:
    """匿名の宣言は、機械可読な側にも効く。

    `victim_learns_killer: false` が prose にしか効いておらず、structured に
    `killer_player_id` が残っていた。いまは cue 抽出がこの key を読んで
    いないので実害は無いが、**読む側が 1 つ増えた瞬間に静かに破れる**。

    「読まれていないから残してよい」は、消費者の一覧を人が覚えていることを
    前提にしている。#914 / #917 で 2 回続けて外した前提と同じ形なので、
    宣言の側に揃えておく。
    """

    def test_scenarios_without_the_declaration_keep_the_killer_id(self) -> None:
        """宣言の無い世界では今までどおり残る。

        消しすぎると、解析用に持っていた情報がどの世界でも失われる。
        """
        from unittest.mock import MagicMock

        from ai_rpg_world.application.observation.services.formatters.player_formatter import (  # noqa: E501
            PlayerObservationFormatter,
        )

        context = MagicMock()
        context.name_resolver.player_name.return_value = "クゼ"
        # 宣言の無い世界 = context に death_semantics が付いていない状態。
        context.death_semantics = None
        formatter = PlayerObservationFormatter(context=context)
        event = MagicMock(aggregate_id=_SENA, killer_player_id=_KUZE)

        output = formatter._format_player_downed(event, _SENA)

        assert output.structured["killer_player_id"] == int(_KUZE)
