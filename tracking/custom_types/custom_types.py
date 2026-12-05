from datetime import datetime
from enum import Enum
from typing import Literal, TypedDict


# Why a posting was permanently excluded. Only content failures exclude
# (README.md): the first four mirror tailoring's CONTENT_FAILURES
# (tailoring/write/write.py) one to one, so the runner can map a WriteError
# by name; USER_REJECTED is the user's explicit reject in the review gate.
# Infrastructure failures and unanswered reviews have no value here: they
# never write a record.
class ExclusionReason(Enum):
    INVALID_JSON = "INVALID_JSON"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    PROMPT_TOO_LONG = "PROMPT_TOO_LONG"
    OUTPUT_TOO_LONG = "OUTPUT_TOO_LONG"
    USER_REJECTED = "USER_REJECTED"


# One file in records/, named filename_stem(id). id, company and title are
# never None: normalize already skipped postings missing any of them.
# reason is None exactly when kind is "applied". date is when the record was
# written (timezone-aware UTC), not the posting's posted_at; JSON has no
# datetime, so write/ stores it as isoformat() and read/ parses it back.
# The generated resume/letter text is added once tailoring is wired in.
class Record(TypedDict):
    id: str
    company: str
    title: str
    requisition_key: str | None
    kind: Literal["applied", "excluded"]
    reason: ExclusionReason | None
    date: datetime


# Which of the three dedup checks matched. DUPLICATE_TITLE is company + title,
# DUPLICATE_REQUISITION is company + requisition_key (only when not None).
class SkipReason(Enum):
    DUPLICATE_ID = "DUPLICATE_ID"
    DUPLICATE_TITLE = "DUPLICATE_TITLE"
    DUPLICATE_REQUISITION = "DUPLICATE_REQUISITION"


class Skip(TypedDict):
    what: str
    reason: SkipReason
    detail: str
