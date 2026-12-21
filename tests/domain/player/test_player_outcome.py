"""PlayerOutcomeEnum が、確定した結末と日本語の名前を持つことを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.player.enum.player_outcome_enum import PlayerOutcomeEnum


class TestPlayerOutcomeEnum:
    """Enum の基本性質。"""

    def test_unresolved(self) -> None:
        """UNRESOLVED は未確定として扱う。"""
        assert PlayerOutcomeEnum.UNRESOLVED.is_resolved is False

    def test_rescued_dead_stranded(self) -> None:
        """RESCUEDDEADSTRANDED は確定として扱う。"""
        assert PlayerOutcomeEnum.RESCUED.is_resolved is True
        assert PlayerOutcomeEnum.DEAD.is_resolved is True
        assert PlayerOutcomeEnum.STRANDED.is_resolved is True

    def test_display_label_japanese(self) -> None:
        """display label は日本語。"""
        assert PlayerOutcomeEnum.RESCUED.display_label == "救助"
        assert PlayerOutcomeEnum.DEAD.display_label == "死亡"
        assert PlayerOutcomeEnum.STRANDED.display_label == "取り残され"
