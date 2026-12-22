from datetime import datetime
from enum import Enum
from typing import Literal, TypedDict


class ExclusionReason(Enum):
    INVALID_JSON = "INVALID_JSON"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    PROMPT_TOO_LONG = "PROMPT_TOO_LONG"
    OUTPUT_TOO_LONG = "OUTPUT_TOO_LONG"
    # tailoring's WriteError.NO_PROJECTS -- the runner looks reasons up by name
    NO_PROJECTS = "NO_PROJECTS"
    USER_REJECTED = "USER_REJECTED"


class Record(TypedDict):
    id: str
    company: str
    title: str
    requisition_key: str | None
    kind: Literal["applied", "excluded"]
    reason: ExclusionReason | None
    date: datetime


class SkipReason(Enum):
    DUPLICATE_ID = "DUPLICATE_ID"
    DUPLICATE_TITLE = "DUPLICATE_TITLE"
    DUPLICATE_REQUISITION = "DUPLICATE_REQUISITION"


class Skip(TypedDict):
    what: str
    reason: SkipReason
    detail: str
