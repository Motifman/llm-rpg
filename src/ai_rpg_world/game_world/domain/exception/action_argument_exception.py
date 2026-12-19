from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class BlankTextArgumentException(GameWorldDomainException):
    error_code = "GAME_WORLD.BLANK_TEXT_ARGUMENT"


class ArgumentWritesBreaksCandidateRowException(GameWorldDomainException):
    error_code = "GAME_WORLD.ARGUMENT_WRITES_BREAKS_CANDIDATE_ROW"
