from datetime import datetime, timezone

from review_gate.name_check import FlaggedName
from sourcing.custom_types.posting import Posting
from tracking.constants.constants import RECORDS
from tracking.custom_types.custom_types import ExclusionReason, Record
from tracking.helpers.helpers import write_file


def create_record(
        post: Posting,
        reason: ExclusionReason | None,
        flagged: list[FlaggedName],
        ) -> Record:
    if post['id'] is None:
        raise ValueError("cannot write a record for a post without an id")
    if post['company'] is None:
        raise ValueError(f"cannot write a record for post {post['id']}: company is None")
    if post['title'] is None:
        raise ValueError(f"cannot write a record for post {post['id']}: title is None")
    return Record(
            id=post['id'],
            company=post['company'],
            title=post['title'],
            requisition_key=post['requisition_key'],
            kind="applied" if reason is None else "excluded",
            reason=reason,
            date=datetime.now(timezone.utc),
            flagged=flagged,
            )


def write_applied(post: Posting) -> Record:
    record = create_record(post, None, [])
    write_file(RECORDS, record)
    return record


# flagged: what the review_gate checks found, each with its sentence. Not only for
# their own reasons: if a sentence was dropped and a later check call then failed,
# the reason is e.g. VALIDATION_ERROR. Empty when nothing was flagged.
def write_excluded(
        post: Posting,
        reason: ExclusionReason,
        flagged: list[FlaggedName],
        ) -> Record:
    record = create_record(post, reason, flagged)
    write_file(RECORDS, record)
    return record
