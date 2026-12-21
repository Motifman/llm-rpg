"""人が倒された観測で、倒した人が分からないはずの受け手に、名前が structured からも漏れないことを保証する (#1609)。"""

from __future__ import annotations

from unittest.mock import MagicMock

from ai_rpg_world.application.observation.services.formatters._formatter_context import (
    ObservationFormatterContext,
)
from ai_rpg_world.application.observation.services.formatters.name_resolver import (
    ObservationNameResolver,
)
from ai_rpg_world.application.observation.services.formatters.player_formatter import (
    PlayerObservationFormatter,
)
from ai_rpg_world.domain.player.event.status_events import PlayerDownedEvent
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world.value_object.spot_id import SpotId
from ai_rpg_world.domain.world_graph.enum.lighting_enum import LightingEnum

SPOT = SpotId(1)
WITNESS = PlayerId(1)
VICTIM = PlayerId(2)
KILLER = PlayerId(3)
NAMES = {1: "ハル", 2: "サヨ", 3: "ゲン"}


def _formatter(
    lighting: LightingEnum = LightingEnum.BRIGHT, victim_learns_killer: bool = True
) -> PlayerObservationFormatter:
    """3 人とも同じ場所にいる。"""
    name_resolver = MagicMock(spec=ObservationNameResolver)
    name_resolver.player_name.side_effect = lambda pid: NAMES[pid.value]
    graph = MagicMock()
    graph.get_entity_spot.return_value = SPOT
    repo = MagicMock()
    repo.find_graph.return_value = graph
    lighting_resolver = MagicMock()
    lighting_resolver.resolve.return_value = lighting
    return PlayerObservationFormatter(
        ObservationFormatterContext(
            name_resolver=name_resolver,
            item_repository=None,
            spot_graph_repository=repo,
            effective_lighting_resolver=lighting_resolver,
            death_semantics=MagicMock(announce_globally=True, victim_learns_killer=victim_learns_killer),
        )
    )


def _downed() -> PlayerDownedEvent:
    return PlayerDownedEvent.create(
        aggregate_id=VICTIM,
        aggregate_type="PlayerStatusAggregate",
        killer_player_id=KILLER,
    )


class TestKillerSeenByABystander:
    """居合わせた人の記録で、倒した人を呼ぶ言葉を保証する。"""

    def test_killer_hidden_by_darkness_is_not_named_in_structured(self) -> None:
        """暗くて倒した人を見分けられないとき、structured に倒した人の名前を足さない。"""
        output = _formatter(lighting=LightingEnum.DARK).format(_downed(), WITNESS)

        assert output is not None
        assert "ゲン" not in str(output.structured)


class TestKillerSeenByTheVictim:
    """倒された本人の記録で、倒した人を呼ぶ言葉を保証する。"""

    def test_killer_withheld_from_the_victim_is_not_named_in_structured(self) -> None:
        """シナリオが本人に倒した人を知らせないとき、structured に倒した人の名前を足さない。"""
        output = _formatter(victim_learns_killer=False).format(_downed(), VICTIM)

        assert output is not None
        assert "ゲン" not in str(output.structured)
