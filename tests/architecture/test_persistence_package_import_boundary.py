"""persistence は、ゲームと Being の両方が使う保存の枠なので、ai_rpg_world 内のほかのパッケージに依存しない。"""

from pathlib import Path

import pytest
from tests.architecture.test_being_package_import_boundary import _violations

_PERSISTENCE_ROOT = Path(__file__).resolve().parents[2] / "src/ai_rpg_world/persistence"


def _persistence_violations(root: Path) -> list[str]:
    return _violations(
        root,
        allowed=("ai_rpg_world.persistence",),
        forbidden=("ai_rpg_world",),
        root_package="ai_rpg_world.persistence",
    )


def test_persistence_imports_only_itself() -> None:
    """persistence の全モジュールで、自分以外の ai_rpg_world の import が無い。"""
    assert _persistence_violations(_PERSISTENCE_ROOT) == []


@pytest.mark.parametrize(
    "source",
    [
        "from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException\n",
        "import ai_rpg_world.being.domain.being_id\n",
        "from ai_rpg_world.domain.common.exception import DomainException\n",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from ai_rpg_world.game_world import domain\n",
    ],
)
def test_import_of_another_package_is_reported(tmp_path: Path, source: str) -> None:
    """ゲーム・Being・共通のドメインへの依存は、型検査用の import も違反として報告する。"""
    (tmp_path / "module.py").write_text(source, encoding="utf-8")
    assert _persistence_violations(tmp_path)
