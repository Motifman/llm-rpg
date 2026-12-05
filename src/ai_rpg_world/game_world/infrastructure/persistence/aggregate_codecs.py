from __future__ import annotations

from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException
from ai_rpg_world.game_world.infrastructure.persistence.ground_items_codec import GroundItemsCodec
from ai_rpg_world.game_world.infrastructure.persistence.group_decision_codec import GroupDecisionCodec
from ai_rpg_world.game_world.infrastructure.persistence.group_membership_codec import GroupMembershipCodec
from ai_rpg_world.game_world.infrastructure.persistence.item_codec import ItemCodec
from ai_rpg_world.game_world.infrastructure.persistence.item_serial_counter_codec import ItemSerialCounterCodec
from ai_rpg_world.game_world.infrastructure.persistence.latest_actions_codec import LatestActionsCodec
from ai_rpg_world.game_world.infrastructure.persistence.missed_notices_codec import MissedNoticesCodec
from ai_rpg_world.game_world.infrastructure.persistence.monster_codec import MonsterCodec
from ai_rpg_world.game_world.infrastructure.persistence.monster_spawn_records_codec import MonsterSpawnRecordsCodec
from ai_rpg_world.game_world.infrastructure.persistence.names_known_by_person_codec import NamesKnownByPersonCodec
from ai_rpg_world.game_world.infrastructure.persistence.object_state_codec import ObjectStateCodec
from ai_rpg_world.game_world.infrastructure.persistence.passage_states_codec import PassageStatesCodec
from ai_rpg_world.game_world.infrastructure.persistence.people_register_codec import PeopleRegisterCodec
from ai_rpg_world.game_world.infrastructure.persistence.person_inventory_codec import PersonInventoryCodec
from ai_rpg_world.game_world.infrastructure.persistence.person_outcomes_codec import PersonOutcomesCodec
from ai_rpg_world.game_world.infrastructure.persistence.person_vitals_codec import PersonVitalsCodec
from ai_rpg_world.game_world.infrastructure.persistence.scenario_progress_codec import ScenarioProgressCodec
from ai_rpg_world.game_world.infrastructure.persistence.sounds_this_tick_codec import SoundsThisTickCodec
from ai_rpg_world.game_world.infrastructure.persistence.spot_atmospheres_codec import SpotAtmospheresCodec
from ai_rpg_world.game_world.infrastructure.persistence.spot_search_progress_codec import SpotSearchProgressCodec
from ai_rpg_world.game_world.infrastructure.persistence.weather_codec import WeatherCodec
from ai_rpg_world.game_world.infrastructure.persistence.whereabouts_codec import WhereaboutsCodec
from ai_rpg_world.game_world.infrastructure.persistence.world_clock_codec import WorldClockCodec
from ai_rpg_world.game_world.infrastructure.persistence.world_ending_codec import WorldEndingCodec
from ai_rpg_world.game_world.infrastructure.persistence.world_flags_codec import WorldFlagsCodec
from ai_rpg_world.game_world.infrastructure.persistence.world_stage_codec import WorldStageCodec
from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs

GAME_WORLD_CODECS = AggregateCodecs(
    [
        WorldClockCodec(),
        WorldFlagsCodec(),
        PersonVitalsCodec(),
        PersonOutcomesCodec(),
        GroupMembershipCodec(),
        PeopleRegisterCodec(),
        ItemCodec(),
        ItemSerialCounterCodec(),
        ObjectStateCodec(),
        PersonInventoryCodec(),
        GroundItemsCodec(),
        SpotSearchProgressCodec(),
        WhereaboutsCodec(),
        PassageStatesCodec(),
        SpotAtmospheresCodec(),
        GroupDecisionCodec(),
        WeatherCodec(),
        WorldEndingCodec(),
        WorldStageCodec(),
        LatestActionsCodec(),
        MissedNoticesCodec(),
        NamesKnownByPersonCodec(),
        ScenarioProgressCodec(),
        MonsterCodec(),
        MonsterSpawnRecordsCodec(),
        SoundsThisTickCodec(),
    ],
    readable_errors=(GameWorldDomainException,),
)
