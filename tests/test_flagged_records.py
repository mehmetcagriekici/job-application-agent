"""A flagged letter isn't kept, so its flagged names and their sentences go into
the log and the exclusion record (2026-12-25). Records are written to a
temporary folder here, never to tracking/records/."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

import pytest

from review_gate.name_check import FlaggedName
from runner import runner
from sourcing.custom_types.posting import Posting
from tailoring.generate import GenerateResult
from tailoring.write.write import WriteError, WriteResult
from tracking.custom_types.custom_types import ExclusionReason
from tracking.read import read as read_module
from tracking.write import write as write_module

FLAGGED = [FlaggedName(name="Java", sentence="I built it in Java.")]
POST = cast(Posting, {
    "id": "lever:acme:1", "ats": "lever", "board": "acme", "company": "Acme",
    "title": "Backend Engineer", "location": "Remote", "description": "Java and Python",
    "url": "https://example.com", "posted_at": datetime(2026, 12, 20, tzinfo=timezone.utc),
    "raw": {}, "employment_type": None, "workplace_type": "remote", "requisition_key": None,
})  # fmt: skip


@pytest.fixture
def records(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(read_module, "RECORDS", tmp_path)
    monkeypatch.setattr(write_module, "RECORDS", tmp_path)
    return tmp_path


def _old_record(**extra: object) -> str:
    return json.dumps(
        {
            "id": "a", "company": "Acme", "title": "Engineer", "requisition_key": None,
            "kind": "excluded", "reason": "UNSUPPORTED_NAME",
            "date": "2026-12-24T10:00:00+00:00", **extra,
        }  # fmt: skip
    )


def test_a_record_without_the_field_still_loads(records: Path) -> None:
    (records / "a.json").write_text(_old_record())
    assert read_module.read()[0]["flagged"] == []


@pytest.mark.parametrize("bad", ["Java", [{"name": "Java"}], ["Java"]])
def test_a_malformed_field_raises(records: Path, bad: object) -> None:
    (records / "a.json").write_text(_old_record(flagged=bad))
    with pytest.raises(ValueError, match="flagged"):
        read_module.read()


@pytest.mark.parametrize("dry_run", [True, False])
def test_runner_logs_and_records_the_sentence(
    records: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, dry_run: bool
) -> None:
    async def fake_source(ats: str) -> tuple[list, list]:
        return [POST], []

    async def fake_generate(*args: object) -> GenerateResult:
        letter = WriteResult(None, WriteError.UNSUPPORTED_NAME, flagged=FLAGGED)
        return GenerateResult(resume=WriteResult("r.pdf"), cover_letter=letter)

    monkeypatch.setattr(runner, "source", fake_source)
    monkeypatch.setattr(runner, "generate", fake_generate)
    passed = {"passed": True, "matching_fact_count": 5, "matching_facts": []}
    monkeypatch.setattr(runner, "evaluate_posting", lambda post, folder: passed)

    with caplog.at_level(logging.INFO):
        asyncio.run(runner.run("lever", 60, 0, 1, dry_run))

    assert "'Java' in \"I built it in Java.\"" in caplog.text
    written = read_module.read()
    if dry_run:
        assert written == []
    else:
        assert written[0]["reason"] is ExclusionReason.UNSUPPORTED_NAME
        assert written[0]["flagged"] == FLAGGED
