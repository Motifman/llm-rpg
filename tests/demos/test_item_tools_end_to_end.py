"""品物の観測の文を組む formatter が、無いメソッドを呼んでいないことを保証する (#390)。"""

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
