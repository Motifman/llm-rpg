from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException, WorldRefusal


class WorldAlreadyEndedException(WorldRefusal):
    error_code = "GAME_WORLD.WORLD_ALREADY_ENDED"


class GroupDecisionAlreadyOpenException(WorldRefusal):
    error_code = "GAME_WORLD.GROUP_DECISION_ALREADY_OPEN"


class GroupDecisionNotOpenException(WorldRefusal):
    error_code = "GAME_WORLD.GROUP_DECISION_NOT_OPEN"


class NoVotersGivenException(WorldRefusal):
    error_code = "GAME_WORLD.NO_VOTERS_GIVEN"


class NoChoicesGivenException(WorldRefusal):
    error_code = "GAME_WORLD.NO_CHOICES_GIVEN"


class VoterNotInDecisionException(WorldRefusal):
    error_code = "GAME_WORLD.VOTER_NOT_IN_DECISION"


class ChoiceNotInDecisionException(WorldRefusal):
    error_code = "GAME_WORLD.CHOICE_NOT_IN_DECISION"


class BallotAlreadyCastException(WorldRefusal):
    error_code = "GAME_WORLD.BALLOT_ALREADY_CAST"


class AbstainNotAllowedException(WorldRefusal):
    error_code = "GAME_WORLD.ABSTAIN_NOT_ALLOWED"


class GroupDecisionLeftOpenAfterEveryoneCastException(GameWorldDomainException):
    error_code = "GAME_WORLD.GROUP_DECISION_LEFT_OPEN_AFTER_EVERYONE_CAST"


class UnknownPersonInOutcomeAnnouncementException(GameWorldDomainException):
    error_code = "GAME_WORLD.UNKNOWN_PERSON_IN_OUTCOME_ANNOUNCEMENT"


class GroupDecisionResultNotTakenEffectException(GameWorldDomainException):
    error_code = "GAME_WORLD.GROUP_DECISION_RESULT_NOT_TAKEN_EFFECT"


class WorldProgressEffectRefusedException(GameWorldDomainException):
    error_code = "GAME_WORLD.WORLD_PROGRESS_EFFECT_REFUSED"


class WorldProgressEffectsDidNotSettleException(GameWorldDomainException):
    error_code = "GAME_WORLD.WORLD_PROGRESS_EFFECTS_DID_NOT_SETTLE"
