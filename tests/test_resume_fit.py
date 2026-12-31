"""write_resume() fits one page by leaving out the profile's own bullets and
projects, then fills the room that's left (2026-12-31)."""

import asyncio
import json

import pytest

from tailoring.write import write
from tailoring.write.write import Resume, WriteError, WriteResult


def _profile(bullets: list[int]) -> dict:
    projects = [
        {
            "name": f"P{i}", "dates": "2026", "stack": ["Go"], "description": "It works.",
            "status": None, "repo": None, "bullets": [f"P{i} bullet {b}" for b in range(n)],
        }
        for i, n in enumerate(bullets)
    ]  # fmt: skip
    return {"summary": "I build things.", "skills": {}, "projects": projects, "personal": {}}


# `room`: how many lines the made-up page holds; a project takes two, a bullet one
def _shown(
    monkeypatch: pytest.MonkeyPatch, bullets: list[int], room: int
) -> tuple[list[int], WriteError | None]:
    on_disk: list[int] = []

    async def fake_render(html: str, path: str, resume: Resume, warn: bool = True) -> WriteResult:
        on_disk[:] = [len(p.bullets) for p in resume.projects]
        fits = sum(2 + n for n in on_disk) <= room
        return WriteResult(path, None if fits else WriteError.OVERFLOW, resume)

    class Template:
        def render(self, **_: object) -> str:
            return ""

    monkeypatch.setattr(write, "_render_to_pdf", fake_render)
    monkeypatch.setattr(write._env, "get_template", lambda _: Template())
    names = [f"P{i}" for i in range(len(bullets))]
    answer = json.dumps({"projects": names})
    result = asyncio.run(write.write_resume(answer, _profile(bullets), "resume.pdf"))
    assert isinstance(result.content, Resume)
    # the file left behind is the version that's returned, not a failed try
    assert on_disk == [len(p.bullets) for p in result.content.projects]
    return on_disk, result.error


@pytest.mark.parametrize(
    ("bullets", "room", "shown"),
    [
        ([4, 3], 20, [4, 3]),  # everything fits
        ([5, 3, 3], 9, [1, 1, 1]),  # one each, and full
        ([5, 3, 3], 10, [2, 1, 1]),  # room for one more: the most relevant project
        ([5, 3, 3], 11, [2, 2, 1]),
        ([1, 3, 3], 10, [1, 2, 1]),  # the first has no more to give
        ([5, 3, 3], 8, [2, 2]),  # the last project had to go
    ],
)
def test_the_page_is_filled(
    monkeypatch: pytest.MonkeyPatch, bullets: list[int], room: int, shown: list[int]
) -> None:
    assert _shown(monkeypatch, bullets, room) == (shown, None)


def test_still_an_overflow_when_nothing_fits(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _shown(monkeypatch, [3, 3], 2) == ([1], WriteError.OVERFLOW)
