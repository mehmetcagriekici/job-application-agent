import re

from review_gate.name_check import ALIASES, is_known

# Enough to make the point; a longer list could push the letter past one page.
_MAX_PROJECTS = 3


# A stack entry's technologies: "Python (FastAPI, Sentence Transformers)" is
# Python, FastAPI and Sentence Transformers. "gRPC (planned)" is none: it's not
# used yet, so the letter can't say it was.
def _technologies(entry: str) -> list[str]:
    if "(planned)" in entry.lower():
        return []
    return [part.strip() for part in re.split(r"[(),/]", entry) if part.strip()]


# Case matters here, unlike in the name check: a requirement is ordinary prose,
# and "go", "rest" and "express" are ordinary words in it. An alias ("golang")
# isn't, so it counts in any case.
def _asked_for(technology: str, requirement: str) -> bool:
    if is_known(technology, requirement, any_case=False):
        return True
    return any(is_known(a, requirement) for a, real in ALIASES.items() if real == technology)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


# The letter's sentence about the stack a quoted years requirement names, e.g.
# "I've used Go in Parcel Tracker API and Event Ticket Queue." Written by code
# since 2026-12-25: a model-written one could claim a technology no project used,
# and once denied one a project did (2026-10-14). `projects` is profile.json's
# whole list, not the matched facts, because matching can miss a project.
#
# None when no project uses anything the requirement names. Saying so instead
# ("None of my projects has used Kotlin") would need code to know that "Kotlin"
# is a technology and "SaaS" isn't; the letter already says there's no
# professional experience.
def stack_sentence(requirements: list[str], projects: list[dict]) -> str | None:
    used_in: dict[str, list[str]] = {}
    for project in projects:
        # dict.fromkeys: a technology listed twice still names the project once
        for technology in dict.fromkeys(t for e in project["stack"] for t in _technologies(e)):
            if any(_asked_for(technology, r) for r in requirements):
                used_in.setdefault(technology, []).append(project["name"])
    if not used_in:
        return None
    parts = [f"{tech} in {_join(names[:_MAX_PROJECTS])}" for tech, names in used_in.items()]
    return f"I've used {'; '.join(parts)}."
