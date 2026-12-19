from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ai_rpg_world.being.domain.memo_book import MemoKind


class BeingDomainException(Exception):
    error_code: str = "DOMAIN_ERROR"


class BeingValidationException(BeingDomainException):
    error_code = "BEING.VALIDATION"


class MemoryTurnValidationException(BeingDomainException):
    error_code = "BEING.MEMORY_TURN_VALIDATION"


class BeingIdValidationException(BeingDomainException):
    error_code = "BEING.ID_VALIDATION"


class PersonaValidationException(BeingDomainException):
    error_code = "BEING.PERSONA_VALIDATION"


class BeingNotFoundException(BeingDomainException):
    error_code = "BEING.NOT_FOUND"


class BeingAttachmentValidationException(BeingDomainException):
    error_code = "BEING.ATTACHMENT_VALIDATION"


class BeingAlreadyAttachedException(BeingDomainException):
    error_code = "BEING.ALREADY_ATTACHED"


class BeingIntroducedToItselfException(BeingDomainException):
    error_code = "BEING.INTRODUCED_TO_ITSELF"


class BeingNotAttachedException(BeingDomainException):
    error_code = "BEING.NOT_ATTACHED"


class BeingSnapshotIncompleteException(BeingDomainException):
    error_code = "BEING.SNAPSHOT_INCOMPLETE"


class BeingSnapshotVersionException(BeingDomainException):
    error_code = "BEING.SNAPSHOT_VERSION"


class EpisodeValidationException(BeingDomainException):
    error_code = "BEING.EPISODE_VALIDATION"


class EpisodeConflictException(BeingDomainException):
    error_code = "BEING.EPISODE_CONFLICT"


class EpisodeNotFoundException(BeingDomainException):
    error_code = "BEING.EPISODE_NOT_FOUND"


class EpisodeRecallLimitExceededException(BeingDomainException):
    error_code = "BEING.EPISODE_RECALL_LIMIT_EXCEEDED"

    def __init__(self, limit: int, message: str | None = None) -> None:
        self.limit = limit
        super().__init__(message or f"at most {limit} episodes can be recalled at once")


class EpisodeWritingResponseException(BeingDomainException):
    error_code = "BEING.EPISODE_WRITING_RESPONSE"


class BackstoryWritingResponseException(BeingDomainException):
    error_code = "BEING.BACKSTORY_WRITING_RESPONSE"


class MemoValidationException(BeingDomainException):
    error_code = "BEING.MEMO_VALIDATION"


class MemoTextTooLongException(MemoValidationException):
    error_code = "BEING.MEMO_TEXT_TOO_LONG"


class MemoProvenanceMissingException(MemoValidationException):
    error_code = "BEING.MEMO_PROVENANCE_MISSING"


class MemoProvenanceOutsideFactException(MemoValidationException):
    error_code = "BEING.MEMO_PROVENANCE_OUTSIDE_FACT"


class MemoHeardSourceFromMissingException(MemoValidationException):
    error_code = "BEING.MEMO_HEARD_SOURCE_FROM_MISSING"


class MemoEpisodeSourceFromMissingException(MemoValidationException):
    error_code = "BEING.MEMO_EPISODE_SOURCE_FROM_MISSING"


class MemoSourceFromNotNeededException(MemoValidationException):
    error_code = "BEING.MEMO_SOURCE_FROM_NOT_NEEDED"


class MemoSourceNotEpisodeHandleException(MemoValidationException):
    error_code = "BEING.MEMO_SOURCE_NOT_EPISODE_HANDLE"


class MemoSourceEpisodeUnknownException(MemoValidationException):
    error_code = "BEING.MEMO_SOURCE_EPISODE_UNKNOWN"

    def __init__(self, handle: str, message: str | None = None) -> None:
        self.handle = handle
        super().__init__(message or f"no episode {handle!r}")


class AcquaintanceValidationException(BeingDomainException):
    error_code = "BEING.ACQUAINTANCE_VALIDATION"


class AcquaintanceDuplicatedException(BeingDomainException):
    error_code = "BEING.ACQUAINTANCE_DUPLICATED"


class VisitedPlacesValidationException(BeingDomainException):
    error_code = "BEING.VISITED_PLACES_VALIDATION"


class MemoLimitReachedException(BeingDomainException):
    error_code = "BEING.MEMO_LIMIT_REACHED"

    def __init__(self, kind: MemoKind, message: str | None = None) -> None:
        self.kind = kind
        super().__init__(message or f"{kind.value} memos are at the limit")


class MemoNotFoundException(BeingDomainException):
    error_code = "BEING.MEMO_NOT_FOUND"

    def __init__(self, handle: str, message: str | None = None) -> None:
        self.handle = handle
        super().__init__(message or f"no memo {handle!r}")


class ShortTermMemoryValidationException(BeingDomainException):
    error_code = "BEING.SHORT_TERM_MEMORY_VALIDATION"


class ShortTermMemoryUnpairedResultException(BeingDomainException):
    error_code = "BEING.SHORT_TERM_MEMORY_UNPAIRED_RESULT"


class ShortTermMemoryStaleBackstoryException(BeingDomainException):
    error_code = "BEING.SHORT_TERM_MEMORY_STALE_BACKSTORY"


class WorkingMemoryOrderException(BeingDomainException):
    error_code = "BEING.WORKING_MEMORY_ORDER"


class BeingAlreadyStoredException(BeingDomainException):
    error_code = "BEING.ALREADY_STORED"


__all__ = [
    "AcquaintanceDuplicatedException",
    "AcquaintanceValidationException",
    "BackstoryWritingResponseException",
    "BeingAlreadyAttachedException",
    "BeingAlreadyStoredException",
    "BeingAttachmentValidationException",
    "BeingDomainException",
    "BeingIdValidationException",
    "BeingIntroducedToItselfException",
    "BeingNotAttachedException",
    "BeingNotFoundException",
    "BeingSnapshotIncompleteException",
    "BeingSnapshotVersionException",
    "BeingValidationException",
    "EpisodeConflictException",
    "EpisodeNotFoundException",
    "EpisodeRecallLimitExceededException",
    "EpisodeValidationException",
    "EpisodeWritingResponseException",
    "MemoEpisodeSourceFromMissingException",
    "MemoHeardSourceFromMissingException",
    "MemoLimitReachedException",
    "MemoNotFoundException",
    "MemoProvenanceMissingException",
    "MemoProvenanceOutsideFactException",
    "MemoSourceEpisodeUnknownException",
    "MemoSourceFromNotNeededException",
    "MemoSourceNotEpisodeHandleException",
    "MemoTextTooLongException",
    "MemoValidationException",
    "MemoryTurnValidationException",
    "PersonaValidationException",
    "ShortTermMemoryStaleBackstoryException",
    "ShortTermMemoryUnpairedResultException",
    "ShortTermMemoryValidationException",
    "VisitedPlacesValidationException",
    "WorkingMemoryOrderException",
]
