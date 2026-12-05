from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, final

from ai_rpg_world.game_world.domain.sound import HeardSound
from ai_rpg_world.game_world.domain.value_object import DescriptionText, SpotId, Ticks, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.route import NoRoute, Route

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.monster import MonsterDoingTexts
    from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, Whereabouts


class MonsterWays(Protocol):
    def route(self, start: SpotId, destination: SpotId) -> Route | NoRoute: ...


@final
@dataclass(frozen=True)
class MoveAlong:
    route: Route

    def carry_out(self, body: MonsterBody, whereabouts: Whereabouts) -> None:
        whereabouts.start_travel(body, self.route)


@final
@dataclass(frozen=True)
class StayPut:
    def carry_out(self, body: MonsterBody, whereabouts: Whereabouts) -> None:
        pass


MonsterMove = MoveAlong | StayPut


@final
@dataclass(frozen=True)
class MonsterSurroundings:
    here: SpotId
    home: SpotId
    heard: tuple[HeardSound, ...]
    ways: MonsterWays
    now: WorldTick
    gives_up_after: Ticks

    def sound_to_follow(self) -> HeardSound | None:
        # 自分の場所で鳴った音では動かない。人がいれば見えるので、聞いて向かう先にならない (D2421-2)
        reachable = [sound for sound in self.heard if sound.origin != self.here and self.can_reach(sound.origin)]
        if not reachable:
            return None
        return max(reachable, key=lambda sound: sound.level.value)

    def can_reach(self, spot: SpotId) -> bool:
        return isinstance(self.ways.route(self.here, spot), Route)

    def move_to(self, spot: SpotId) -> MonsterMove:
        if spot == self.here:
            return StayPut()
        route = self.ways.route(self.here, spot)
        if isinstance(route, NoRoute):
            return StayPut()
        return MoveAlong(route)


@final
@dataclass(frozen=True)
class Resting:
    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        sound = around.sound_to_follow()
        if sound is None:
            return self
        return Investigating(spot=sound.origin, since=around.now)

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return StayPut()

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.resting


@final
@dataclass(frozen=True)
class Investigating:
    spot: SpotId
    since: WorldTick

    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        sound = around.sound_to_follow()
        if sound is not None:
            return Investigating(spot=sound.origin, since=around.now)
        if self.since.has_passed(around.gives_up_after, around.now) or not (
            self.spot == around.here or around.can_reach(self.spot)
        ):
            return Returning().after_sensing(around)
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return around.move_to(self.spot)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.investigating


@final
@dataclass(frozen=True)
class Returning:
    def after_sensing(self, around: MonsterSurroundings) -> MonsterState:
        if around.here == around.home:
            return Resting()
        return self

    def next_move(self, around: MonsterSurroundings) -> MonsterMove:
        return around.move_to(around.home)

    def doing_in(self, texts: MonsterDoingTexts) -> DescriptionText:
        return texts.returning


MonsterState = Resting | Investigating | Returning
