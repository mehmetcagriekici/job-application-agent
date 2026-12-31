"""The letter's sentence about the stack a quoted years requirement names is
written by code from profile.json (2026-12-25): a model-written one could claim a
technology no project used, and once denied one a project did (2026-10-14)."""

import json
from pathlib import Path

import pytest

from tailoring.gaps.stack_sentence import stack_sentence

EXAMPLE = Path(__file__).parents[1] / "source_of_truth.example" / "profile.json"
PROJECTS = json.loads(EXAMPLE.read_text())["projects"]


@pytest.mark.parametrize(
    ("requirement", "sentence"),
    [
        # a project uses it, so it can't be denied
        ("3+ years with TypeScript", "I've used TypeScript in Habit Dashboard."),
        ("2+ years of Golang", "I've used Go in Parcel Tracker API and Event Ticket Queue."),
        # no project uses any of them: nothing is claimed
        ("5+ years building backend services with Rust, Kotlin or Kafka", None),
        # only what's used is named
        ("3+ years with Rust or Redis", "I've used Redis in Event Ticket Queue."),
        # the two real requirements of 2026-12-24 name no technology
        ("3+ years of full-stack software engineering experience", None),
        ("2+ years of frontend software engineering experience.", None),
        # ordinary words, not Go, REST and Express
        ("3+ years; you go the extra mile, express ideas and like to rest", None),
    ],
)
def test_stack_sentence(requirement: str, sentence: str | None) -> None:
    assert stack_sentence([requirement], PROJECTS) == sentence


def test_no_requirement_no_sentence() -> None:
    assert stack_sentence([], PROJECTS) is None


def test_technologies_in_parentheses_and_at_most_three_projects() -> None:
    projects = [{"name": n, "stack": ["Python (FastAPI, Celery)"]} for n in ("A", "B", "C", "D")]
    assert stack_sentence(["2+ years with FastAPI"], projects) == "I've used FastAPI in A, B and C."


# 2026-12-31: a letter listed gRPC as part of a project where it's only planned
def test_a_planned_technology_is_not_claimed() -> None:
    projects = [{"name": "A", "stack": ["Go", "gRPC (planned)"]}]
    assert stack_sentence(["3+ years with gRPC"], projects) is None
    assert stack_sentence(["3+ years with Go and gRPC"], projects) == "I've used Go in A."
