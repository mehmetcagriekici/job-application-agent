import json
import time
from pathlib import Path

from matching.custom_types.custom_types import MatchResult
from matching.matcher.matcher import evaluate_posting
from sourcing.custom_types.posting import Posting
from sourcing.source import source
from tailoring.generate import generate
from tracking.dedup.dedup import dedup
from tracking.read.read import read as tr_read

SOURCE_OF_TRUTH_DIR = Path(__file__).parent.parent / "source_of_truth"
OUTPUT_DIR = Path(__file__).parent / "output"


def load_json(file: str):
    with open(f"{SOURCE_OF_TRUTH_DIR}/{file}.json", "r") as f:
        content = f.read()
        if not content.strip():
            return None
        return json.loads(content)


async def run(
        ats: str,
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
    posts, skips = await source(ats)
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
    attempts = 0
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
