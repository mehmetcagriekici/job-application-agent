import json
from datetime import datetime
from pathlib import Path
from typing import Any


# Returns (path, parsed JSON) pairs, so a bad record can be reported by
# filename.
def read_file(path: Path) -> list[tuple[Path, Any]]:
    data: list[tuple[Path, Any]] = []
    for file_path in path.glob('*.json'):
        with open(file_path, 'r') as f:
            data.append((file_path, json.load(f)))
    return data


def parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)
