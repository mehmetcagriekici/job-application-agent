"""The runner's outcomes, with generate() made up (2026-12-31). Records go to a
temporary folder, never to tracking/records/."""

import asyncio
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
from tracking.custom_types.custom_types import ExclusionReason, Record
from tracking.read import read as read_module
from tracking.write import write as write_module


def _post(id: str) -> Posting:
    return cast(Posting, {
        "id": id, "ats": "lever", "board": "acme", "company": "Acme", "title": f"Engineer {id}",
        "location": "Remote", "description": "Go", "url": "https://example.com",
        "posted_at": datetime(2026, 12, 20, tzinfo=timezone.utc), "raw": {},
        "employment_type": None, "workplace_type": "remote", "requisition_key": None,
    })  # fmt: skip


@pytest.fixture(autouse=True)
def records(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(read_module, "RECORDS", tmp_path)
    monkeypatch.setattr(write_module, "RECORDS", tmp_path)


def _run(
    monkeypatch: pytest.MonkeyPatch, results: dict[str, GenerateResult], dry_run: bool
) -> list[Record]:
    async def fake_source(ats: str) -> tuple[list, list]:
        return [_post(id) for id in results], []

    async def fake_generate(facts: object, post: Posting, *_: object) -> GenerateResult:
        return results[str(post["id"])]

    monkeypatch.setattr(runner, "source", fake_source)
    monkeypatch.setattr(runner, "generate", fake_generate)
    passed = {"passed": True, "matching_fact_count": 5, "matching_facts": []}
    monkeypatch.setattr(runner, "evaluate_posting", lambda post, folder: passed)
    asyncio.run(runner.run("lever", 60, 0, len(results), dry_run))
    return read_module.read()


OVERFLOW = GenerateResult(
    resume=WriteResult("r.pdf"), cover_letter=WriteResult(None, WriteError.OVERFLOW)
)


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_letter_over_one_page_is_excluded(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, dry_run: bool
) -> None:
    with caplog.at_level(logging.INFO):
        written = _run(monkeypatch, {"a": OVERFLOW}, dry_run)
    assert "OVERFLOW skipping post a: cover letter failed" in caplog.text
    assert "GENERATED" not in caplog.text
    assert [r["reason"] for r in written] == ([] if dry_run else [ExclusionReason.OVERFLOW])


def test_a_finished_application_is_logged_with_what_was_dropped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    flagged = [FlaggedName(name=n, sentence="It uses Rust and NATS.") for n in ("Rust", "NATS")]
    good = GenerateResult(
        resume=WriteResult("out/a_resume.pdf"),
        cover_letter=WriteResult("out/a_cover_letter.pdf", flagged=flagged),
    )
    with caplog.at_level(logging.INFO):
        written = _run(monkeypatch, {"a": good, "b": OVERFLOW}, dry_run=False)
    lines = [r.getMessage() for r in caplog.records]
    i = lines.index(
        "GENERATED Acme | Engineer a | a | resume out/a_resume.pdf"
        " | cover letter out/a_cover_letter.pdf | 1 sentence(s) dropped"
    )
    assert lines[i + 1] == "  dropped from its letter: It uses Rust and NATS."
    assert [r["id"] for r in written] == ["b"]  # nothing is submitted, so no record for a
