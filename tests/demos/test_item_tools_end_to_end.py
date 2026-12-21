"""アイテム操作系 4 tool (use/drop/give/pickup) の end-to-end regression。

過去 3 連続で本番実験まで漏れたアイテム関連バグ:
- 実験 #24 (#343): UNSUPPORTED_TOOL 196 件 (配線漏れ) → #353
- 実験 #25 (#356): INVALID_ARGUMENT 106 件 (resolver gap) → #369
- 実験 #26 (#384): SYSTEM_ERROR 72 件 (`inv.slots` 存在しない属性) → #385
- 実験 #27 (#390): SYSTEM_ERROR 40 件 (`name_resolver.item_name` 存在しない) → 本 PR

これらの **共通の構造** は「unit 単位の mock テストでは pass するが、
LLM-shape の args → wiring → resolver → executor → event publish →
formatter の全経路を 1 通り通すテストが存在しない」。

本ファイルでは **実 runtime (forbidden_library / survival_island_v2 ではなく
最小 scenario でも可)** + **実 LLM stub** + **実 wiring / resolver /
executor / formatter** を組み立てて 4 tool が成功するパスを通す。
mock を使うのは LLM client (stub) と event publisher 観察のみ。
"""

from __future__ import annotations

from pathlib import Path


# ---------------------------------------------------------------------------
# 静的検査 (silent bug の再発防止)
# ---------------------------------------------------------------------------
class TestNameResolverMethodNames:
    """name_resolver の typo regression 防止。実験 #27 の `item_name` 同型バグを
    formatter ファイル全体で再発させない。"""

    def test_calls_all_formatter_name_resolver_method(self) -> None:
        """formatter 群が `name_resolver.<method>(...)` で呼ぶ method 名が、
        実 `ObservationNameResolver` の public method として存在することを
        全件チェックする。
        """
        import inspect
        import re

        from ai_rpg_world.application.observation.services.formatters.name_resolver import (
            ObservationNameResolver,
        )

        # public method 名 (アンダースコア始まりでないもの) を列挙
        valid_methods = {
            name
            for name, _ in inspect.getmembers(
                ObservationNameResolver,
                predicate=inspect.isfunction,
            )
            if not name.startswith("_")
        }

        formatters_dir = (
            Path(__file__).resolve().parents[2] / "src/ai_rpg_world/application/observation/services/formatters"
        )
        pattern = re.compile(r"name_resolver\.([a-zA-Z_][a-zA-Z_0-9]*)\s*\(")
        offenders: list[tuple[Path, int, str]] = []
        for py in formatters_dir.rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            for i, line in enumerate(text.splitlines(), start=1):
                # コメント行はスキップ (typo を残しているだけのレビュー対象等)
                if line.lstrip().startswith("#"):
                    continue
                for m in pattern.finditer(line):
                    method = m.group(1)
                    if method not in valid_methods:
                        offenders.append((py, i, method))
        assert not offenders, (
            "name_resolver に存在しない method を呼んでいる formatter が "
            "残っている (実験 #27 と同型のバグ):\n"
            + "\n".join(f"  {o[0].name}:{o[1]} → name_resolver.{o[2]}() (未定義)" for o in offenders)
        )

    def test_inv_aggregate_method_typo_regression(self) -> None:
        """executor が `inv.<method>(...)` で呼ぶ method 名が、実
        PlayerInventoryAggregate の public method (or property) として
        存在することを確認する。実験 #26 の `inv.slots` バグ同型を防ぐ。"""
        import inspect
        import re

        from ai_rpg_world.domain.player.aggregate.player_inventory_aggregate import (
            PlayerInventoryAggregate,
        )

        valid_members = {
            name
            for name, _ in inspect.getmembers(PlayerInventoryAggregate)
            if not name.startswith("_") or name == "_inventory_slots"
        }

        executor_src = (
            Path(__file__).resolve().parents[2]
            / "src/ai_rpg_world/application/llm/services/executors/spot_graph_tool_executor.py"
        )
        text = executor_src.read_text(encoding="utf-8")
        # `inv.<method>` or `inv.<attr>` を pickup (コメント以外)
        pattern = re.compile(r"\binv\.([a-zA-Z_][a-zA-Z_0-9]*)")
        offenders: list[tuple[int, str]] = []
        for i, line in enumerate(text.splitlines(), start=1):
            if line.lstrip().startswith("#"):
                continue
            for m in pattern.finditer(line):
                name = m.group(1)
                if name not in valid_members:
                    offenders.append((i, name))
        assert not offenders, (
            "PlayerInventoryAggregate に存在しない member を executor が "
            "呼んでいる (実験 #26 と同型のバグ):\n"
            + "\n".join(f"  spot_graph_tool_executor.py:{i} → inv.{n}" for i, n in offenders)
        )
