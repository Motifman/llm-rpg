from __future__ import annotations

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import LookingAround
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition
from ai_rpg_world.game_world.domain.condition.flag_conditions import FlagIsRaisedCondition
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration
from ai_rpg_world.game_world.domain.declaration.verb import DistantView, DistantViewsDeclaration
from ai_rpg_world.game_world.domain.value_object import DescriptionText, FlagId, SpotId, WorldTick
from tests.game_world.domain.condition._builders import world

_VILLAGE_ON_FIRE = FlagDeclaration(
    flag_id=FlagId("village_on_fire"), meaning=DescriptionText("村が燃えている"), initially_raised=False
)
_ROOFS = DescriptionText("谷の向こうに村の屋根が見える")
_SMOKE = DescriptionText("村の方角から黒い煙が上がっている")
_ALWAYS = AllOfCondition(children=(), failure_text=NoText())
_ROOFS_VIEW = DistantView(when=_ALWAYS, text=_ROOFS, seen_in_dark=False)


def _mountain_path_views(*views: DistantView) -> DistantViewsDeclaration:
    return DistantViewsDeclaration(spot_id=SpotId("mountain_path"), views=views)


def _on_fire() -> FlagIsRaisedCondition:
    return FlagIsRaisedCondition(flag=_VILLAGE_ON_FIRE, failure_text=NoText())


_SMOKE_VIEW = DistantView(when=_on_fire(), text=_SMOKE, seen_in_dark=True)


def _world_with_village_on_fire() -> WorldSession:
    a_world = world()
    a_world.aggregates().flags().raise_flag(_VILLAGE_ON_FIRE, LookingAround(WorldTick(0)))
    return a_world


class TestDistantViewsSeenNow:
    """DistantViewsDeclaration.seen_now が、条件の満たされた遠景だけを書いた順に返すことを保証する。"""

    def test_view_without_condition_is_always_seen(self) -> None:
        """条件の無い (いつも満たされる) 遠景「谷の向こうに村の屋根が見える」は、旗が何も立っていなくても見える。"""
        views = _mountain_path_views(_ROOFS_VIEW)

        assert views.seen_now(world().facts()) == (_ROOFS_VIEW,)

    def test_view_whose_condition_does_not_hold_is_not_seen(self) -> None:
        """村が燃えている旗が立っていないとき、「黒い煙」の遠景は見えず、条件の無い屋根だけが見える。"""
        views = _mountain_path_views(_ROOFS_VIEW, _SMOKE_VIEW)

        assert views.seen_now(world().facts()) == (_ROOFS_VIEW,)

    def test_every_view_whose_condition_holds_is_seen_in_written_order(self) -> None:
        """村が燃えている旗が立つと、屋根と煙の 2 つが、書いた順のまま両方見える (物の見え方と違い、1 つに絞らない)。"""
        views = _mountain_path_views(_ROOFS_VIEW, _SMOKE_VIEW)

        assert views.seen_now(_world_with_village_on_fire().facts()) == (_ROOFS_VIEW, _SMOKE_VIEW)

    def test_no_views_are_seen_from_a_spot_without_views(self) -> None:
        """遠景を 1 つも書いていない場所からは、何も見えない。"""
        assert _mountain_path_views().seen_now(world().facts()) == ()
