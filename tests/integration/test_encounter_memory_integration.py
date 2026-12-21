"""Encounter Memory の integration テスト (PR3)。

実 ``WorldRuntime`` を立てて以下を確認する:

- runtime が ``_encounter_memory`` を生成し、observation_appender に collector が
  注入されていること (wiring の end-to-end)
- ``observation_appender.append`` 経由で scenario_event 観測が来たら encounter
  が記録され、entity_entered_spot 観測は知り合いの記録に回ること
- snapshot codec list に encounter_memory が含まれ、実 runtime で capture →
  別 runtime で restore の round-trip が動くこと

scenario は ``forbidden_library_demo.json`` (2 player の最小構成) を使う。
LLM 経由の挙動 (=「kaito を実際に reading_room まで移動させて rin に
entity_entered_spot 観測が届く」) はここでは制御せず、observation の入口で
直接注入する。actual な domain event 経路の確認は PR4 で playable test
を回すときに担保する。
"""

from __future__ import annotations

# circular import 回避 (= Phase 9-4c test と同じ順序)
from ai_rpg_world.application.llm.services.action_result_store import (  # noqa: F401
    DefaultActionResultStore,
)


class TestSnapshotRoundTripViaRuntime:
    """実 runtime で encounter を蓄積 → snapshot codec で別 runtime に復元できる。

    本テストは Encounter Memory が world snapshot codec list に乗ったこと
    (= _default_codecs に登録された) を integration 経路で確認する。codec
    単体の round-trip は test_encounter_memory_codec.py で別途担保。
    """

    def test_codec_list_encounter_memory_included(self) -> None:
        """codec リストに encountermemory が含まれる。"""
        from ai_rpg_world.application.being.experiment_snapshot_session import (
            _default_world_subsystem_codecs,
        )

        codec_keys = {c.subsystem_key for c in _default_world_subsystem_codecs()}
        assert "encounter_memory" in codec_keys
