from __future__ import annotations

from ai_rpg_world.being.contract.errors import ContractViolation
from ai_rpg_world.domain.being.exception.being_exceptions import BeingDomainException
from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException
from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs
from ai_rpg_world.play_session.domain.play_session_exception import PlaySessionDomainException
from ai_rpg_world.play_session.infrastructure.persistence.cast_codec import CastCodec
from ai_rpg_world.play_session.infrastructure.persistence.turn_rounds_codec import TurnRoundsCodec

READABLE_ERRORS = (PlaySessionDomainException, GameWorldDomainException, BeingDomainException, ContractViolation)

PLAY_SESSION_CODECS = AggregateCodecs([CastCodec(), TurnRoundsCodec()], readable_errors=READABLE_ERRORS)
