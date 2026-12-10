import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from tailoring.generate import filename_stem
from tracking.custom_types.custom_types import ExclusionReason, Record


def to_json(o):
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, ExclusionReason):
        return o.value
    raise TypeError(f"can't serialize {o!r}")


def write_file(path: Path, record: Record) -> Path:
    json_str = json.dumps(record, default=to_json, ensure_ascii=False, indent=2)
    path.mkdir(parents=True, exist_ok=True)
    final = path / f"{filename_stem(record['id'])}.json"
    if final.exists():
        raise FileExistsError(f"record already exists for post {record['id']}: {final.name}")
    tmp = final.with_name(final.name + ".tmp")
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(json_str)
    os.replace(tmp, final)
    return final


def normalize_string(text: str) -> str:
    return ' '.join(text.casefold().split())


def read_file(path: Path) -> list[tuple[Path, Any]]:
    data: list[tuple[Path, Any]] = []
    for file_path in path.glob('*.json'):
        with open(file_path, 'r') as f:
            data.append((file_path, json.load(f)))
    return data


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)
