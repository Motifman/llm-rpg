from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class PersonNamedInStatusEffectTextException(GameWorldDomainException):
    error_code = "GAME_WORLD.PERSON_NAMED_IN_STATUS_EFFECT_TEXT"


class BlankStatusEffectTextException(GameWorldDomainException):
    error_code = "GAME_WORLD.BLANK_STATUS_EFFECT_TEXT"


class StatusEffectTicksBelowTwoException(GameWorldDomainException):
    error_code = "GAME_WORLD.STATUS_EFFECT_TICKS_BELOW_TWO"
