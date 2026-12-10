from datetime import datetime, timezone

from sourcing.custom_types.posting import Posting
from tracking.constants.constants import RECORDS
from tracking.custom_types.custom_types import ExclusionReason, Record
from tracking.helpers.helpers import write_file


def create_record(
        post: Posting,
        reason: ExclusionReason | None,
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
            )


def write_applied(post: Posting) -> Record:
    record = create_record(post, None)
    write_file(RECORDS, record)
    return record


def write_excluded(post: Posting, reason: ExclusionReason) -> Record:
    record = create_record(post, reason)
    write_file(RECORDS, record)
    return record

