from __future__ import annotations

from typing import Protocol

from ai_rpg_world.game_world.domain.condition.aggregate_readings import (
    GroundItemsReading,
    GroupDecisionReading,
    GroupMembershipReading,
    ItemReading,
    LatestActionsReading,
    MissedNoticesReading,
    MonsterReading,
    MonsterSpawnRecordsReading,
    NamesKnownReading,
    ObjectStateReading,
    PassageStatesReading,
    PeopleRegisterReading,
    PersonInventoryReading,
    PersonOutcomesReading,
    PersonVitalsReading,
    ScenarioProgressReading,
    SpotAtmospheresReading,
    SpotSearchProgressReading,
    WeatherReading,
    WhereaboutsReading,
    WorldClockReading,
    WorldEndingReading,
    WorldFlagsReading,
    WorldStageReading,
)
from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.progress import GroupDecisionDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    DayNightDeclaration,
    NoDayNight,
    NoWeather,
    WeatherDeclaration,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.value_object import MonsterId, ObjectId, PersonId, SpotId, Ticks, WorldTick


class WorldFacts(Protocol):
    def now(self) -> WorldTick: ...

    def ticks_to_wait(self, declared: Ticks) -> Ticks:
        """何かが起きてからの時間を待つ条件は、待つ長さをここに尋ねる。直に比べると【選べる操作】の「まだできない」から漏れる (D2702)。"""
        ...

    def as_if_waits_were_over(self) -> WorldFacts: ...

    def rules(self) -> WorldRules: ...

    def day_night(self) -> DayNightDeclaration | NoDayNight: ...

    def weather_declaration(self) -> WeatherDeclaration | NoWeather: ...

    def nouns(self) -> DeclaredNouns: ...

    def random(self) -> RandomSource: ...

    def people(self) -> tuple[PersonId, ...]: ...

    def people_register(self) -> PeopleRegisterReading: ...

    def whereabouts(self) -> WhereaboutsReading: ...

    def passages(self) -> PassageStatesReading: ...

    def atmospheres(self) -> SpotAtmospheresReading: ...

    def outcomes(self) -> PersonOutcomesReading: ...

    def membership(self) -> GroupMembershipReading: ...

    def clock(self) -> WorldClockReading: ...

    def ending(self) -> WorldEndingReading: ...

    def weather(self) -> WeatherReading | NoWeather: ...

    def world_stage(self) -> WorldStageReading | NoWorldStages: ...

    def flags(self) -> WorldFlagsReading: ...

    def scenario_progress(self) -> ScenarioProgressReading: ...

    def latest_actions(self) -> LatestActionsReading: ...

    def vitals(self, person: PersonId) -> PersonVitalsReading: ...

    def inventory(self, person: PersonId) -> PersonInventoryReading: ...

    def item(self, item: ItemInstanceId) -> ItemReading: ...

    def object_state(self, obj: ObjectId) -> ObjectStateReading: ...

    def ground_items(self, spot: SpotId) -> GroundItemsReading: ...

    def search_progress(self, spot: SpotId) -> SpotSearchProgressReading: ...

    def monster(self, monster: MonsterId) -> MonsterReading: ...

    def monster_spawn_records(self) -> MonsterSpawnRecordsReading: ...

    def missed_notices(self, person: PersonId) -> MissedNoticesReading: ...

    def names_known_by(self, person: PersonId) -> NamesKnownReading: ...

    def group_decision(self, decision: GroupDecisionDeclaration) -> GroupDecisionReading: ...
