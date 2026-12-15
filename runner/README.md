# runner

The run loop: calls every built module in order for one ATS. The only module that imports all the others — none of them imports it.

**Language: Python** — `run()` lives in the shared Python service (decided 2026-10-07: Python owns the run loop; Go only starts a run and bridges finished applications to the TypeScript form filler). Until the Go side exists, it's started by hand.

**In progress — nothing submits yet.** The steps follow the run lifecycle in `../README.md`.

## `run(ats, run_duration, application_cap, generate_limit, dry_run)`

1. **Load once per run** from `../source_of_truth/`: `profile.json` (a dict) and `known-gaps.json`'s `known_gaps` list — `generate()` raises on an empty list, and the whole file's dict would break every gap lookup. A malformed file raises `ValueError`.
2. **Source** — `source(ats)` → postings + sourcing skips.
3. **Dedup** — `dedup(postings, read())` → kept + dedup skips.
4. **Match** — `evaluate_posting()` per posting, kept as `(Posting, MatchResult)` pairs (the result doesn't carry its posting); only `passed` ones go on.
5. **Rank** — most fit facts, then newest `posted_at`, then `id` ascending. Two stable sorts: id first, then (fact count, date) descending.
6. **Generate, top down** — `generate(result["matching_facts"], posting, profile, [], known_gaps, OUTPUT_DIR)`. `questions` is `[]` until `form_automation/` reads application forms; `generate()` then skips the form-answers call. Before each call: stop at `generate_limit` attempts (every attempt counts, whatever its outcome) or when `run_duration` seconds have passed (`time.monotonic()`), checked before the call so a ~1 h call never starts just before a limit.
7. **Not built yet:** classifying each `GenerateResult` (below), the end-of-run report, the re-check before submit, submission.

## Parameters

- `run_duration` — seconds.
- `application_cap` — submitted applications; unused until there's a submitter.
- `generate_limit` — `generate()` attempts, any outcome. Separate from `application_cap`, which stays about submissions.
- `dry_run` — `True`: **nothing the run does outlives it** — no tracking records (and later no submissions or emails); only the PDFs and the report. `False` before `form_automation/`: content failures write real exclusion records; successes can't be submitted and get no record.

## Outcome of one generation (designed, not built)

`GenerateResult` (a dataclass — attribute access) has three slots, `resume`, `cover_letter`, `application`, filled in order; generation stops at the first failure, so later slots stay `None`. A slot is `None` (never ran) or has `.error` (`None` = worked, a `WriteError` = how it failed). Tailoring groups the errors (`../tailoring/write/write.py`); most serious first:

| Error | Outcome | Real run | Dry run |
|---|---|---|---|
| in `INFRASTRUCTURE_FAILURES` | stop the run | no record | no record |
| in `CONTENT_FAILURES` | exclude | `write_excluded(post, ExclusionReason[error.name])` + report | report "would exclude" |
| `WriteError.OVERFLOW` | review (one-page overflow emails the user) | report; email later | report |
| none | success | later: review gate, submit, `write_applied` | report |

Undecided: `UNANSWERED` / `ANSWER_TOO_LONG` (form answers — can't occur while `questions` is `[]`).

## End-of-run report (not built)

Sourcing and dedup skips (`Skip` with a `SkipReason` Enum, grouped by reason), exclusions (written or "would exclude"), and what was generated. Sourcing's and tracking's `Skip` share a shape but not an Enum, so the joined list needs a union type.

## Files

- `output/` — generated PDFs, git-ignored (personal details).
- Paths are built from `__file__` (`SOURCE_OF_TRUTH_DIR`, `OUTPUT_DIR`), never relative to the working directory.
