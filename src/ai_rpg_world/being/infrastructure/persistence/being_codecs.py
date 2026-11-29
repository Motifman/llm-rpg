from __future__ import annotations

from ai_rpg_world.being.domain.short_term_memory import ShortTermMemoryMemento
from ai_rpg_world.being.infrastructure.persistence.acquaintance_roster_codec import AcquaintanceRosterCodec
from ai_rpg_world.being.infrastructure.persistence.being_codec import BeingCodec
from ai_rpg_world.being.infrastructure.persistence.episode_codec import EpisodeCodec
from ai_rpg_world.being.infrastructure.persistence.memo_book_codec import MemoBookCodec
from ai_rpg_world.being.infrastructure.persistence.memory_turn_codec import MemoryTurnCodec
from ai_rpg_world.being.infrastructure.persistence.visited_places_codec import VisitedPlacesCodec
from ai_rpg_world.domain.being.exception.being_exceptions import BeingDomainException
from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs

BEING_CODECS = AggregateCodecs(
    [
        BeingCodec(),
        MemoryTurnCodec(),
        EpisodeCodec(),
        MemoBookCodec(),
        AcquaintanceRosterCodec(),
        VisitedPlacesCodec(),
    ],
    readable_errors=(BeingDomainException,),
)

#: まだ codec を登録していない集約。短期記憶の codec は大きいので次の PR で足し、そのときにこの表を空にする (#2346)。
NOT_YET_REGISTERED: frozenset[type] = frozenset({ShortTermMemoryMemento})
