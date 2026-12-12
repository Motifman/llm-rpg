from __future__ import annotations

from enum import Enum

from ai_rpg_world.game_world.domain.lighting.sight_quality import SeesClearly, SeesNothing, SeesShapes, SightQuality


class Lighting(Enum):
    BRIGHT = "BRIGHT"
    DUSKY = "DUSKY"
    DARK = "DARK"
    PITCH_DARK = "PITCH_DARK"

    def sight(self) -> SightQuality:
        return _SIGHT[self]

    def one_step_brighter(self) -> Lighting:
        return _ONE_STEP_BRIGHTER[self]

    def sight_from_next_spot(self) -> SightQuality:
        return _SIGHT_FROM_NEXT_SPOT[self]


_SIGHT: dict[Lighting, SightQuality] = {
    Lighting.BRIGHT: SeesClearly(),
    Lighting.DUSKY: SeesClearly(),
    Lighting.DARK: SeesShapes(),
    Lighting.PITCH_DARK: SeesNothing(),
}

_ONE_STEP_BRIGHTER: dict[Lighting, Lighting] = {
    Lighting.BRIGHT: Lighting.BRIGHT,
    Lighting.DUSKY: Lighting.BRIGHT,
    Lighting.DARK: Lighting.DUSKY,
    Lighting.PITCH_DARK: Lighting.DARK,
}

# 通路の向こうは、同じ場所にいるより 1 段見えにくい。薄暗い隣の人は見分けられず、暗い隣は何も見えない (#2040)
_SIGHT_FROM_NEXT_SPOT: dict[Lighting, SightQuality] = {
    Lighting.BRIGHT: SeesClearly(),
    Lighting.DUSKY: SeesShapes(),
    Lighting.DARK: SeesNothing(),
    Lighting.PITCH_DARK: SeesNothing(),
}
