"""review_gate's name check: a cover letter naming something the model wasn't
given is never rendered or sent. Rust and NATS are what a real run invented
(2026-12-16)."""

import asyncio
import json
from pathlib import Path

import pytest

from review_gate.name_check import check_cover_letter, find_names, is_known
from tailoring.write import write
from tailoring.write.write import CONTENT_FAILURES, WriteError, WriteResult
from tracking.custom_types.custom_types import ExclusionReason

EXAMPLE = Path(__file__).parents[1] / "source_of_truth.example" / "profile.json"
PERSONAL = json.loads(EXAMPLE.read_text())["personal"]
FACTS = [
    {"doc_id": "project:Parcel Tracker API", "content": '{"stack": ["Go", "PostgreSQL"]}'},
    {"doc_id": "skill:backend:Express", "content": "Express, Node.js, CI/CD"},
]
HONEST = "I built Parcel Tracker API in Go. PostgreSQL stores it, and I've added CI/CD."
INVENTED = "I built Parcel Tracker API in Go, and I'm moving it to Rust and NATS."


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("I built it with Rust and NATS.", ["Rust", "NATS"]),
        ("It uses Node.js. The API runs on AWS.", ["Node.js", "API", "AWS"]),
        ("gRPC connects them, with C++ and Go-based parts.", ["gRPC", "C++", "Go"]),
        ("Many tools, e.g. Rust.", ["Rust"]),
        ("Built with care, and I've tested it.", []),
        # accepted miss: a sentence's first word is capitalized anyway
        ("Rust is my main language.", []),
    ],
)
def test_find_names(text: str, names: list[str]) -> None:
    assert find_names(text) == names


@pytest.mark.parametrize(
    ("name", "allowed", "known"),
    [
        ("Go", "built with Go", True),
        ("Go", "stored in MongoDB", False),
        ("docker", "Docker, AWS", True),
        ("Postgres", "uses PostgreSQL", False),
        ("C++", "written in C++.", True),
        ("C", "written in C++.", False),
        ("Node.js", "nodexjs", False),
    ],
)
def test_is_known(name: str, allowed: str, known: bool) -> None:
    assert is_known(name, allowed) is known


def test_honest_letter_is_clean() -> None:
    assert check_cover_letter(HONEST, None, FACTS, []) == []


def test_invented_names_are_flagged() -> None:
    assert check_cover_letter(INVENTED, None, FACTS, []) == ["Rust", "NATS"]


def test_only_stack_gap_may_name_the_quoted_requirement() -> None:
    quote = ["3+ years with Kotlin"]
    gap = "None of my projects has used Kotlin."
    assert check_cover_letter(HONEST, gap, FACTS, quote) == []
    assert check_cover_letter(HONEST, gap, FACTS, []) == ["Kotlin"]
    assert check_cover_letter("I built it in Kotlin.", None, FACTS, quote) == ["Kotlin"]


def test_company_name_is_allowed_but_nothing_else_from_the_posting() -> None:
    text = "I built it in Go, much like what Acme does with Rust."
    assert check_cover_letter(text, None, FACTS, [], company="Acme") == ["Rust"]
    assert check_cover_letter(text, None, FACTS, []) == ["Acme", "Rust"]


@pytest.mark.parametrize(
    ("experience", "error", "renders"),
    [(HONEST, None, 1), (INVENTED, WriteError.UNSUPPORTED_NAME, 0)],
)
def test_flagged_letter_is_never_rendered(
    monkeypatch: pytest.MonkeyPatch, experience: str, error: WriteError | None, renders: int
) -> None:
    rendered = []

    async def fake_render(html: str, path: str, content: write.CoverLetter) -> WriteResult:
        rendered.append(path)
        return WriteResult(path=path, content=content)

    monkeypatch.setattr(write, "_render_to_pdf", fake_render)
    # company and role aren't in the facts: code adds them, so they never flag
    result = asyncio.run(
        write.write_cover_letter(
            json.dumps({"experience": experience}),
            personal=PERSONAL,
            output_path="letter.pdf",
            gap_texts=[],
            facts=FACTS,
            requirements=[],
            role="Platform Engineer",
            company="Acme",
        )
    )
    assert result.error is error
    assert len(rendered) == renders


def test_every_content_failure_has_an_exclusion_reason() -> None:
    # the runner does ExclusionReason[error.name]; a missing name would crash it
    assert {e.name for e in CONTENT_FAILURES} <= {r.name for r in ExclusionReason}
