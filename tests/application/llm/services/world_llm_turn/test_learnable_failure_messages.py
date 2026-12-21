"""失敗 DTO に有効ラベルを埋め込んで LLM が失敗から学べるようにする挙動 (F1/F2)。

Issue #154 のデモで Gemma 4 / gpt-5-mini ともに display name (例: ``"操作盤"``) を
``target_label`` に渡し続けて INVALID_TARGET_LABEL を繰り返した。失敗 message に
有効ラベル一覧 + remediation を載せて学習可能にする。

F1 対象:
- INVALID_TARGET_LABEL (interact)
- INVALID_DESTINATION_LABEL (travel_to)
- INVALID_WHISPER (whisper)

F2 対象:
- spot_graph_explore の「新しい発見はなかった」を、可視オブジェクト併記に強化
"""

from __future__ import annotations

from ai_rpg_world.application.llm.contracts.dtos import ToolRuntimeTargetDto
from ai_rpg_world.application.llm.services.failure_helpers import (
    list_destination_labels,
    list_object_labels,
    list_player_labels,
    list_targets_of_kind,
)


def _make_target(label: str, kind: str, display_name: str) -> ToolRuntimeTargetDto:
    """テスト用ヘルパー: 必須フィールドだけ埋めた ``ToolRuntimeTargetDto``。

    本番と同じ frozen dataclass を使うことで、helper の型契約が
    ``ToolRuntimeTargetDto`` に固定されていることを保証する (review HIGH 反映)。
    """
    return ToolRuntimeTargetDto(label=label, kind=kind, display_name=display_name)


class TestListTargetsHelpers:
    """`list_targets_of_kind` / 各 wrapper の出力形式。"""

    def test_lists_label_with_display_name(self) -> None:
        """候補一覧はプロンプトに表示される名前だけを quote 付きで出力する。"""
        targets = {
            "OBJ1": _make_target("OBJ1", "spot_graph_object", "操作盤"),
            "OBJ2": _make_target("OBJ2", "spot_graph_object", "コンソール"),
            "S1": _make_target("S1", "spot_graph_destination", "中央廊下"),
        }
        result = list_object_labels(targets)
        assert result == '"操作盤" / "コンソール"'

    def test_destination_helper_filters_by_kind(self) -> None:
        """destination 用 helper は object kind を含めず、スポット名だけを出す。"""
        targets = {
            "OBJ1": _make_target("OBJ1", "spot_graph_object", "操作盤"),
            "S1": _make_target("S1", "spot_graph_destination", "中央廊下"),
        }
        result = list_destination_labels(targets)
        assert result == '"中央廊下"'

    def test_player_helper_filters_by_kind(self) -> None:
        """player 用 helper は player kind だけ、名前で列挙する。"""
        targets = {
            "P1": _make_target("P1", "spot_graph_player", "リン"),
            "OBJ1": _make_target("OBJ1", "spot_graph_object", "操作盤"),
        }
        result = list_player_labels(targets)
        assert result == '"リン"'

    def test_empty_targets_returns_empty_string(self) -> None:
        """対応 kind が無いと空文字列を返す。"""
        targets = {"S1": _make_target("S1", "spot_graph_destination", "廊下")}
        assert list_object_labels(targets) == ""
        assert list_player_labels(targets) == ""

    def test_target_without_display_name_is_hidden(self) -> None:
        """表示名の無い内部候補は、旧ラベルを LLM に出さないため一覧から隠す。"""
        targets = {"OBJ1": _make_target("OBJ1", "spot_graph_object", "")}
        assert list_object_labels(targets) == ""

    def test_unknown_kind_is_ignored(self) -> None:
        """未知 kind は出力に含めない (新 kind 追加時の安全側挙動)。"""
        targets = {"X1": _make_target("X1", "some_future_kind", "未来")}
        assert list_targets_of_kind(targets, "spot_graph_object") == ""
