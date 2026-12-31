from datetime import datetime
from enum import Enum
from typing import Literal, TypedDict

from review_gate.name_check import FlaggedName


class ExclusionReason(Enum):
    INVALID_JSON = "INVALID_JSON"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    PROMPT_TOO_LONG = "PROMPT_TOO_LONG"
    OUTPUT_TOO_LONG = "OUTPUT_TOO_LONG"
    # tailoring's WriteError names -- the runner looks reasons up by name
    OVERFLOW = "OVERFLOW"
    NO_PROJECTS = "NO_PROJECTS"
    UNSUPPORTED_NAME = "UNSUPPORTED_NAME"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
    IRRELEVANT = "IRRELEVANT"


class Record(TypedDict):
    id: str
    company: str
    title: str
    requisition_key: str | None
    kind: Literal["applied", "excluded"]
    reason: ExclusionReason | None
    date: datetime
    # What the review_gate checks flagged, each with its sentence, to judge the
    # flags by -- whatever the reason (see write/write.py). Empty when nothing was
    # flagged, and for records written before 2026-12-25.
    flagged: list[FlaggedName]


class SkipReason(Enum):
    DUPLICATE_ID = "DUPLICATE_ID"
    DUPLICATE_TITLE = "DUPLICATE_TITLE"
    DUPLICATE_REQUISITION = "DUPLICATE_REQUISITION"


class Skip(TypedDict):
    what: str
    reason: SkipReason
    detail: str
