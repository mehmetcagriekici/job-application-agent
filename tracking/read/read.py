from pathlib import Path
from typing import Any

from tracking.constants.constants import MALFORMED_RECORD, RECORDS
from tracking.custom_types.custom_types import ExclusionReason, Record
from tracking.helpers.helpers import parse_time, read_file

KINDS = ('applied', 'excluded')
REASONS = {r.value for r in ExclusionReason}


def malformed(path: Path, why: str) -> ValueError:
    return ValueError(f"{MALFORMED_RECORD} {path.name}: {why}")


def check_valid_record(d: Any, path: Path):
    if not isinstance(d, dict):
        raise malformed(path, "not a JSON object")
    for key in ('id', 'company', 'title', 'date'):
        if not isinstance(d.get(key), str):
            raise malformed(path, f"{key} must be a string, got {d.get(key)!r}")
    if d.get('kind') not in KINDS:
        raise malformed(path, f"kind must be one of {KINDS}, got {d.get('kind')!r}")
    for key in ('requisition_key', 'reason'):
        if key not in d:
            raise malformed(path, f"missing key {key}")
    if d['requisition_key'] is not None and not isinstance(d['requisition_key'], str):
        req = d['requisition_key']
        raise malformed(path,
                            f"requisition_key must be a string or null, got {req!r}"
                            )
    if d['reason'] is not None and d['reason'] not in REASONS:
        raise malformed(path, f"unknown reason {d['reason']!r}")
    if (d['kind'] == 'applied') != (d['reason'] is None):
        raise malformed(path, f"kind {d['kind']!r} with reason {d['reason']!r}")
    # optional: records written before 2026-12-25 don't have it
    flagged = d.get('flagged', [])
    if not isinstance(flagged, list) or not all(
            isinstance(f, dict)
            and isinstance(f.get('name'), str)
            and isinstance(f.get('sentence'), str)
            for f in flagged):
        raise malformed(path, f"flagged must be a list of name + sentence, got {flagged!r}")


def read() -> list[Record]:
    data = read_file(RECORDS)
    records: list[Record] = []
    for path, d in data:
        check_valid_record(d, path)
        try:
            date = parse_time(d['date'])
        except ValueError:
            raise malformed(path, f"date is not ISO format, got {d['date']!r}") from None
        if date.tzinfo is None:
            raise malformed(path, f"date has no timezone, got {d['date']!r}")
        record = Record(
                id=d['id'],
                company=d['company'],
                title=d['title'],
                requisition_key=d['requisition_key'],
                kind=d['kind'],
                reason=ExclusionReason(d['reason']) if d['reason'] is not None else None,
                date=date,
                flagged=d.get('flagged', []),
                )
        records.append(record)
    return records
