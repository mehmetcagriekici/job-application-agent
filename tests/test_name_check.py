"""review_gate's name check: a sentence naming something the model wasn't given is
dropped from the cover letter (what generate() does with it: test_llm_check.py).
Rust and NATS are what a real run invented (2026-12-16)."""

import asyncio
import json
from pathlib import Path

import pytest

from matching.document_builder.document_builder import build_source_of_truth_documents
from matching.matcher.matcher import is_fit_fact
from review_gate.name_check import check_cover_letter, find_names, find_strengthening, is_known
from tailoring.write import write
from tailoring.write.write import CONTENT_FAILURES, WriteResult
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
        ("It went from 800MB+ to ~68MB, and 8.47GB to 1.95GB.", []),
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
        ("Rust", "we trust it", False),
    ],
)
def test_is_known(name: str, allowed: str, known: bool) -> None:
    assert is_known(name, allowed) is known


def _names(text: str, facts: list[dict] | None = None, **allowed: str) -> list[str]:
    facts = FACTS if facts is None else facts
    return [f["name"] for f in check_cover_letter(text, facts, **allowed)]


def test_honest_letter_is_clean() -> None:
    assert check_cover_letter(HONEST, FACTS) == []


def test_invented_names_are_flagged_with_their_sentence() -> None:
    assert check_cover_letter(f"It has 41 tests. {INVENTED}", FACTS) == [
        {"name": "Rust", "sentence": INVENTED},
        {"name": "NATS", "sentence": INVENTED},
    ]


def test_company_name_is_allowed_but_nothing_else_from_the_posting() -> None:
    text = "I built it in Go, much like what Acme does with Rust."
    assert _names(text, company="Acme") == ["Rust"]
    assert _names(text) == ["Acme", "Rust"]


# facts as the pipeline builds them, from the example profile
@pytest.fixture(scope="module")
def example_facts() -> list[dict]:
    documents, _ = build_source_of_truth_documents(str(EXAMPLE.parent))
    return [{"doc_id": d.id, "content": d.content} for d in documents if is_fit_fact(d.id)]


@pytest.mark.parametrize(
    "honest",
    [
        "It exposes several APIs to its clients.",
        "It returns JSON, does CRUD, and has a CLI over a DB.",
        "I wrote it in Golang and store it in Postgres.",
        "I finished it in March 2026.",
        "The image shrank from 8.47GB to 1.95GB.",
        "I'm building it from Izmir.",
    ],
)
def test_honest_wording_is_not_flagged(example_facts: list[dict], honest: str) -> None:
    # project facts only: matching doesn't always return the skills
    projects = [f for f in example_facts if f["doc_id"].startswith("project:")]
    assert _names(honest, projects, location=PERSONAL["location"]) == []


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("I'm moving it to Rust and NATS.", ["Rust", "NATS"]),
        # an alias or a month needs the real one in the facts
        ("I wrote it in Golang on Postgres.", ["Golang", "Postgres"]),
        ("I finished it in March.", ["March"]),
    ],
)
def test_unsupported_wording_is_flagged(text: str, names: list[str]) -> None:
    python_only = [{"doc_id": "skill:languages:Python", "content": "Python"}]
    assert _names(text, python_only) == names


def test_an_uppercase_s_is_not_a_plural() -> None:
    assert _names("I put it on NATS.", [{"doc_id": "x", "content": "NAT"}]) == ["NATS"]


# what the model once could write in stack_gap: the field is gone, and in
# "experience" a technology no fact names is flagged
@pytest.mark.parametrize(
    ("claim", "names"),
    [
        ("My Parcel Tracker API uses Rust and Kafka.", ["Rust", "Kafka"]),
        ("I have five years with Kotlin.", ["Kotlin"]),
    ],
)
def test_false_stack_claims(example_facts: list[dict], claim: str, names: list[str]) -> None:
    assert list(write.COVER_LETTER_JSON_SCHEMA["properties"]) == ["experience"]
    assert _names(claim, example_facts) == names


def test_a_stack_gap_from_the_model_never_reaches_the_letter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_render(html: str, path: str, content: write.CoverLetter) -> WriteResult:
        return WriteResult(path=path, content=content)

    monkeypatch.setattr(write, "_render_to_pdf", fake_render)
    denial = "None of my projects has used TypeScript."
    result = asyncio.run(
        write.write_cover_letter(
            json.dumps({"experience": HONEST, "stack_gap": denial}),
            personal=PERSONAL,
            output_path="letter.pdf",
            gap_texts=["No professional experience yet.", "I've used Go in Parcel Tracker API."],
            role="Platform Engineer",
            company="Acme",
        )
    )
    assert result.error is None
    assert isinstance(result.content, write.CoverLetter)
    assert denial not in str(result.content)
    assert result.content.gaps == (
        "No professional experience yet. I've used Go in Parcel Tracker API."
    )


def test_every_content_failure_has_an_exclusion_reason() -> None:
    # the runner does ExclusionReason[error.name]; a missing name would crash it
    assert {e.name for e in CONTENT_FAILURES} <= {r.name for r in ExclusionReason}


PLAIN = [{"doc_id": "project:A", "content": "A RAG class with an injected provider, in Go."}]


@pytest.mark.parametrize(
    ("sentence", "words"),
    [
        # real letters, 2026-12-17 to 2026-12-31
        ("I have worked extensively on the Health-records RAG API project.", ["extensively"]),
        ("The provider is injected to allow seamless switching.", ["seamless"]),
        ("I built systems that combine robust backend infrastructure.", ["robust"]),
        ("These reflect hands-on experience in production-like environments.",
         ["hands-on", "production-like"]),
        ("I designed scalable services in Go that run in production.", ["scalable", "production"]),
        # honest ones from the same letters
        ("I reduced Docker image sizes significantly, from 800MB to 68MB.", []),
        ("Every output field is validated against a strict enum set.", []),
        ("It uses strongly typed messages and a deep learning model.", []),
    ],
)  # fmt: skip
def test_words_stronger_than_the_facts(sentence: str, words: list[str]) -> None:
    assert find_strengthening(sentence, PLAIN) == words


def test_a_strong_word_is_fine_if_the_fact_has_it() -> None:
    facts = [{"doc_id": "project:A", "content": "Bedrock (for production), robustly tested"}]
    assert find_strengthening("Bedrock is for production, with robust tests.", facts) == []
    # "production" in a fact doesn't make anything production-like
    assert find_strengthening("It ran in a production-like setup.", facts) == ["production-like"]
