"""tool 引数名の分類と、行動履歴へ保存する射影を保証する。"""


from ai_rpg_world.application.llm.services.action_summary_format import (
    project_action_arguments_for_history,
)


def test_projection_keeps_copyable_values_and_only_free_text_names() -> None:
    """完全一致値は正規形で残し、自由文は値を保存せず引数名だけ残す。"""

    identifiers, free_text_names = project_action_arguments_for_history(
        {
            "target_label": "当番表",
            "action_name": "write_note",
            "parameters": {"text": "長い本文をここへ書く"},
            "say_inline": "書いておこう",
            "stealth": False,
            "handles": ["ep_a", "ep_b"],
            "inner_thought": "すぐ下の専用行に出る",
        }
    )

    assert identifiers == {
        "action_name": "write_note",
        "handles": '["ep_a","ep_b"]',
        "stealth": "false",
        "target_label": "当番表",
    }
    assert free_text_names == ("parameters", "say_inline")
    assert "長い本文をここへ書く" not in repr((identifiers, free_text_names))
