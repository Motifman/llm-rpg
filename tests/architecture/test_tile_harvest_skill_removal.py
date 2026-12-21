"""採取とスキルの退役した実行経路を再導入せず、装備の値を残す。"""

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2] / "src/ai_rpg_world"


def test_tile_harvest_application_is_removed() -> None:
    """タイル専用の採取アプリケーションはディレクトリごと存在しない。"""
    assert not (_ROOT / "application" / "harvest").exists()


def test_skill_domain_keeps_proposals_and_equipment_values() -> None:
    """スキルのドメインサービスには進化提案だけが残り、装備の値は存在する。"""
    services = _ROOT / "domain/skill/service"
    assert {path.name for path in services.glob("*.py")} == {
        "__init__.py",
        "skill_proposal_domain_service.py",
    }
    for name in ("skill_spec", "skill_deck"):
        assert (_ROOT / "domain/skill/value_object" / f"{name}.py").is_file()
