"""The runner's ranking and outcomes, with sourcing and generate() made up
(2026-12-31). Records go to a
temporary folder, never to tracking/records/."""

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from review_gate.name_check import FlaggedName
from runner import __main__ as command
from runner import runner
from runner.custom_types.custom_types import InfrastructureError
from sourcing.custom_types.posting import Posting
from tailoring.generate import GenerateResult
from tailoring.write.write import (
    CONTENT_FAILURES,
    INFRASTRUCTURE_FAILURES,
    WriteError,
    WriteResult,
)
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
    asyncio.run(runner.run(["lever"], 60, 0, len(results), dry_run))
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


def _posting(id: str, title: str, facts: int, day: int = 20, company: str = "Acme") -> Posting:
    posted = datetime(2026, 12, day, tzinfo=timezone.utc)
    post = {**_post(id), "title": title, "company": company, "posted_at": posted, "raw": facts}
    return cast(Posting, post)


def _generated(
    monkeypatch: pytest.MonkeyPatch, sites: dict[str, list[Posting]], ats: list[str], limit: int = 9
) -> list[str]:
    """The ids generate() was called for, in order."""
    order: list[str] = []

    async def fake_source(name: str) -> tuple[list[Posting], list]:
        return sites[name], []

    async def fake_generate(facts: object, post: Posting, *_: object) -> GenerateResult:
        order.append(str(post["id"]))
        return GenerateResult(resume=WriteResult("r"), cover_letter=WriteResult("c"))

    # `raw` carries the made-up number of matching facts; under 5 doesn't pass
    def fake_match(post: Posting, folder: str) -> dict:
        n = cast(int, post["raw"])
        return {"passed": n >= 5, "matching_fact_count": n, "matching_facts": []}

    monkeypatch.setattr(runner, "source", fake_source)
    monkeypatch.setattr(runner, "generate", fake_generate)
    monkeypatch.setattr(runner, "evaluate_posting", fake_match)
    asyncio.run(runner.run(ats, 60, 0, limit, True))
    return order


SITES = {
    "greenhouse": [_posting("g1", "A", 6), _posting("g2", "B", 9), _posting("g3", "C", 4)],
    "ashby": [_posting("a1", "D", 8, day=10), _posting("a2", "E", 8, day=22)],
    "lever": [_posting("l1", "F", 10)],
}


def test_postings_from_every_ats_are_ranked_together(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        order = _generated(monkeypatch, SITES, list(SITES))
    # most facts first, then the newest; g3 doesn't pass
    assert order == ["l1", "g2", "a2", "a1", "g1"]
    ranked = [m for r in caplog.records if (m := r.getMessage()).startswith("RANKED")]
    assert ranked[0] == "RANKED 1 | 10 facts | Acme | F | l1" and len(ranked) == 5


def test_the_limit_counts_across_every_ats(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _generated(monkeypatch, SITES, list(SITES), limit=2) == ["l1", "g2"]


def test_one_ats_can_still_be_run_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _generated(monkeypatch, SITES, ["ashby"]) == ["a2", "a1"]


def test_a_job_on_two_ats_is_generated_once(monkeypatch: pytest.MonkeyPatch) -> None:
    sites = {
        "greenhouse": [_posting("g1", "Engineer", 6)],
        "lever": [_posting("l1", "engineer", 9)],
    }
    assert _generated(monkeypatch, sites, ["greenhouse", "lever"]) == ["g1"]


@pytest.mark.parametrize(
    ("args", "ats"), [([], ["greenhouse", "ashby", "lever"]), (["lever"], ["lever"])]
)
def test_the_command_line(monkeypatch: pytest.MonkeyPatch, args: list[str], ats: list[str]) -> None:
    called: dict = {}

    async def fake_run(ats: list[str], **options: object) -> None:
        called.update(options, ats=ats)

    monkeypatch.setattr(command, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["runner", *args])
    command.main()
    assert called["ats"] == ats and called["dry_run"] is True


def test_no_application_starts_once_the_time_is_up(monkeypatch: pytest.MonkeyPatch) -> None:
    # every application takes 40 s of a 60 s run: the second starts at 40 s and
    # still finishes, the third would start at 80 s
    clock = {"now": 0.0}
    order: list[str] = []

    async def slow_generate(facts: object, post: Posting, *_: object) -> GenerateResult:
        order.append(str(post["id"]))
        clock["now"] += 40
        return GenerateResult(resume=WriteResult("r"), cover_letter=WriteResult("c"))

    async def fake_source(ats: str) -> tuple[list, list]:
        return [_post(id) for id in ("a", "b", "c")], []

    passed = {"passed": True, "matching_fact_count": 5, "matching_facts": []}
    monkeypatch.setattr(runner, "source", fake_source)
    monkeypatch.setattr(runner, "generate", slow_generate)
    monkeypatch.setattr(runner, "evaluate_posting", lambda post, folder: passed)
    # only the runner's clock: asyncio needs the real one
    monkeypatch.setattr(runner, "time", SimpleNamespace(monotonic=lambda: clock["now"]))
    asyncio.run(runner.run(["lever"], 60, 0, 9, True))
    assert order == ["a", "b"]


@pytest.mark.parametrize("error", [e for e in WriteError if e in INFRASTRUCTURE_FAILURES])
@pytest.mark.parametrize("dry_run", [True, False])
def test_a_broken_machine_ends_the_run_without_a_record(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: WriteError,
    dry_run: bool,
) -> None:
    down = GenerateResult(resume=WriteResult(None, error))
    good = GenerateResult(resume=WriteResult("r"), cover_letter=WriteResult("c"))
    with caplog.at_level(logging.INFO), pytest.raises(InfrastructureError) as raised:
        _run(monkeypatch, {"a": good, "b": down, "c": good}, dry_run)
    assert raised.value.reason is error
    assert read_module.read() == []  # b comes back next run
    # what was finished before is in the log, and so is the skip that ended the run
    assert "GENERATED Acme | Engineer a" in caplog.text
    assert f"{error.name} skipping post b: resume failed" in caplog.text
    assert "Engineer c | c | resume" not in caplog.text


@pytest.mark.parametrize("error", [e for e in WriteError if e in CONTENT_FAILURES])
def test_only_a_real_run_excludes_a_failed_posting(
    monkeypatch: pytest.MonkeyPatch, error: WriteError
) -> None:
    failed = {"a": GenerateResult(resume=WriteResult(None, error))}
    assert _run(monkeypatch, failed, dry_run=True) == []
    written = _run(monkeypatch, failed, dry_run=False)
    assert [(r["id"], r["kind"], r["reason"]) for r in written] == [
        ("a", "excluded", ExclusionReason[error.name])
    ]
