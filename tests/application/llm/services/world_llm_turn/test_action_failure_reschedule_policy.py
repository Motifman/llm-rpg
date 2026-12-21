"""修正可能な行動失敗が既存の本人向け観測から次ターンを予約することを保証する。"""

from __future__ import annotations

from ai_rpg_world.application.llm.contracts.dtos import (
    is_reschedulable_error_code,
)


class TestRecoverableActionFailureCodes:
    """プロンプト内の情報で直せる interact 失敗を次ターン予約の対象として固定する。"""

    def test_interaction_precondition_failed_is_reschedulable(self) -> None:
        """前提不足は失敗理由を読んで別行動へ切り替えられるため次ターンを予約する。"""
        assert is_reschedulable_error_code("INTERACTION_PRECONDITION_FAILED")

    def test_invalid_target_label_is_reschedulable(self) -> None:
        """対象名の未解決は移動先名の未解決と同様に候補から直せるため次ターンを予約する。"""
        assert is_reschedulable_error_code("INVALID_TARGET_LABEL")

    def test_interaction_action_not_found_is_reschedulable(self) -> None:
        """未定義 action は返された利用可能一覧から選び直せるため次ターンを予約する。"""
        assert is_reschedulable_error_code("INTERACTION_ACTION_NOT_FOUND")
