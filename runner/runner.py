import json
import logging
import os
import time
from pathlib import Path

from matching.custom_types.custom_types import MatchResult
from matching.matcher.matcher import evaluate_posting
from runner.custom_types.custom_types import GenerationSkip, InfrastructureError
from sourcing.custom_types.posting import Posting, Skip
from sourcing.source import source
from tailoring.generate import GenerateResult, generate
from tailoring.write.write import CONTENT_FAILURES, INFRASTRUCTURE_FAILURES, WriteError
from tracking.custom_types.custom_types import ExclusionReason
from tracking.dedup.dedup import dedup
from tracking.read.read import read as tr_read
from tracking.write.write import write_excluded

AGENT_DIR = Path(__file__).parent.parent
SOURCE_OF_TRUTH_DIR = Path(
    os.environ.get("SOURCE_OF_TRUTH_DIR")
    or next(d for d in (AGENT_DIR / "source_of_truth", AGENT_DIR / "source_of_truth.example")
            if d.exists())
)
OUTPUT_DIR = Path(__file__).parent / "output"

logger = logging.getLogger(__name__)


def load_json(file: str):
    with open(f"{SOURCE_OF_TRUTH_DIR}/{file}.json", "r") as f:
        content = f.read()
        if not content.strip():
            return None
        return json.loads(content)


def failed_step(result: GenerateResult) -> tuple[str, WriteError] | None:
    steps = (
        ("resume", result.resume),
        ("cover letter", result.cover_letter),
        ("application", result.application),
    )
    for label, step in steps:
        if step is not None and step.error is not None:
            return label, step.error
    return None


# One line per finished application, then one per sentence the checks dropped from
# its letter. Logged right away, not at the end like the skips, so it's there even
# if a later posting ends the run.
def log_generated(post: Posting, result: GenerateResult) -> None:
    resume, letter = result.resume, result.cover_letter
    # a sentence flagged for two reasons was still dropped once
    dropped = list(dict.fromkeys(f["sentence"] for f in letter.flagged)) if letter else []
    logger.info(
        "GENERATED %s | %s | %s | resume %s | cover letter %s | %d sentence(s) dropped",
        post["company"],
        post["title"],
        post["id"],
        resume.path if resume else None,
        letter.path if letter else None,
        len(dropped),
    )
    for sentence in dropped:
        logger.info("  dropped from its letter: %s", sentence)


async def run(
        ats: list[str],
        run_duration: int,
        application_cap: int,
        generate_limit: int,
        dry_run: bool,
        ):
    started = time.monotonic()
    profile = load_json("profile")
    if not isinstance(profile, dict):
        raise ValueError("profile.json from source of truth is invalid")
    known_gaps = load_json("known-gaps")
    if not isinstance(known_gaps, dict) or not isinstance(known_gaps.get("known_gaps"), list):
        raise ValueError("known-gaps.json from source of truth is invalid")
    # One list from every ATS before anything else looks at it: dedup catches a job
    # posted on two of them, and the best posting is the best on all of them.
    posts: list[Posting] = []
    skips: list[Skip] = []
    for name in ats:
        found, not_found = await source(name)
        posts += found
        skips += not_found
    records = tr_read()
    dup_posts, dup_skips = dedup(posts, records)
    passing_posts_and_results: list[tuple[Posting, MatchResult]] = []
    for p in dup_posts:
        r = evaluate_posting(p, str(SOURCE_OF_TRUTH_DIR))
        if r["passed"]:
            passing_posts_and_results.append((p, r))
    passing_posts_and_results.sort(key=lambda pr: pr[0]["id"] or "")
    passing_posts_and_results.sort(
            key=lambda pr:
            (pr[1]["matching_fact_count"],
             pr[0]["posted_at"].timestamp() if pr[0]["posted_at"] else 0,
             ),
            reverse=True)
    # the ranking as it stands, so the log shows what was next when a run ends early
    for place, (p, r) in enumerate(passing_posts_and_results, 1):
        logger.info(
            "RANKED %d | %d facts | %s | %s | %s",
            place, r["matching_fact_count"], p["company"], p["title"], p["id"],
        )
    attempts = 0
    generation_skips: list[GenerationSkip] = []
    try:
        for post, result in passing_posts_and_results:
            if attempts >= generate_limit:
                break
            if time.monotonic() - started >= run_duration:
                break
            attempts += 1
            generate_result = await generate(
                    result["matching_facts"],
                    post,
                    profile,
                    [],
                    known_gaps["known_gaps"],
                    str(OUTPUT_DIR)
                    )
            failure = failed_step(generate_result)
            if failure is not None:
                label, error = failure
                # only the cover letter is checked; [] when nothing was flagged in it
                letter = generate_result.cover_letter
                flagged = letter.flagged if letter is not None else []
                if not dry_run and error in CONTENT_FAILURES:
                    write_excluded(post, ExclusionReason[error.name], flagged)
                generation_skips.append(GenerationSkip(
                    what=f"skipping post {post['id']}",
                    reason=error,
                    detail=f"{label} failed" + "".join(
                        f' -- {f["name"]!r}: "{f["sentence"]}"' for f in flagged),
                    ))
                if error in INFRASTRUCTURE_FAILURES:
                    raise InfrastructureError(f"{post['id']}: {label} failed ({error.name})", error)
                continue
            log_generated(post, generate_result)
    finally:
        for skip in skips + dup_skips + generation_skips:
            logger.info("%s %s: %s", skip["reason"].name, skip["what"], skip["detail"])
