# runner

The run loop: calls every built module in order for every ATS, ranked together (since 2026-12-31), or for one. The only module that imports all the others — none of them imports it.

**Language: Python** — `run()` lives in the shared Python service (decided 2026-10-07: Python owns the run loop). It's started by hand — v1 has no orchestrator above it (2026-12-16).

**In progress — nothing submits yet.** The steps follow the run lifecycle in `../README.md`. Started from the terminal (`__main__.py`, below).

## `run(ats, run_duration, application_cap, generate_limit, dry_run)`

1. **Load once per run** from `../source_of_truth/`: `profile.json` (a dict) and `known-gaps.json`'s `known_gaps` list — `generate()` raises on an empty list, and the whole file's dict would break every gap lookup. A malformed file raises `ValueError`.
2. **Source** — `source(name)` for each ATS in `ats` (a list), into one list of postings and one of skips, before anything else looks at them: dedup also catches a job posted on two ATSs (the first one sourced is kept).
3. **Dedup** — `dedup(postings, read())` → kept + dedup skips.
4. **Match** — `evaluate_posting()` per posting, kept as `(Posting, MatchResult)` pairs (the result doesn't carry its posting); only `passed` ones go on.
5. **Rank** — most fit facts, then newest `posted_at`, then `id` ascending. Two stable sorts: id first, then (fact count, date) descending. The whole ranking is logged, one `RANKED {place} | {n} facts | {company} | {title} | {id}` line each.
6. **Generate, top down** — `generate(result["matching_facts"], posting, profile, [], known_gaps, OUTPUT_DIR)`. `questions` is `[]` until `form_automation/` reads application forms; `generate()` then skips the form-answers call. Before each call: stop at `generate_limit` attempts (every attempt counts, whatever its outcome) or when `run_duration` seconds have passed (`time.monotonic()`), checked only before the call: an application that starts just before `run_duration` still finishes, so a run can go about 20 minutes over.
7. **Handle the outcome** of each `generate()` (below).
8. **Log every skip** — sourcing, dedup and generation — at `INFO`, in a `finally` around the generation loop, so a run that ends on an exception still logs what it collected.
9. **Not built yet:** submission and `write_applied` for a successful generation, the re-check before submit.

## Parameters

- `run_duration` — seconds.
- `application_cap` — submitted applications; unused until there's a submitter.
- `generate_limit` — `generate()` attempts, any outcome. Separate from `application_cap`, which stays about submissions.
- `dry_run` — `True`: **nothing the run does outlives it** — no tracking records (and later no submissions); only the PDFs and the report. `False` before `form_automation/`: content failures write real exclusion records; successes can't be submitted and get no record.

## Outcome of one generation

`GenerateResult` (a dataclass — attribute access) has three slots, `resume`, `cover_letter`, `application`, filled in order; generation stops at the first failure, so later slots stay `None`. A slot is `None` (never ran) or has `.error` (`None` = worked, a `WriteError` = how it failed). `failed_step(result)` returns the first failed step as `(label, error)`, or `None`. Every failure becomes a `GenerationSkip` (`what` "skipping post {id}", `reason` the `WriteError`, `detail` "{step} failed", plus what the `review_gate/` checks flagged, each with its sentence); tailoring's groups (`../tailoring/write/write.py`) decide the rest:

| Error | Outcome | Real run | Dry run |
|---|---|---|---|
| in `INFRASTRUCTURE_FAILURES` | end the run: raise `InfrastructureError` (message + `.reason`) | no record | no record |
| in `CONTENT_FAILURES` | exclude, next posting | `write_excluded(post, ExclusionReason[error.name], flagged)` + skip | skip only |
| none | `GENERATED` log line; later: submit, `write_applied` | no record yet | no record |

`write_excluded` runs only when `not dry_run and error in CONTENT_FAILURES` — those nine errors are exactly `ExclusionReason`'s names, so the lookup can't fail; without the second condition an infrastructure failure raised `KeyError` (and would have excluded a posting that only failed because Ollama was down). `GenerationSkip.reason` is tailoring's `WriteError`, not a runner Enum, and there's no outcome field — it follows from the reason.

Not wired yet: `UNANSWERED` / `ANSWER_TOO_LONG` (form answers) are to be excluded like the content failures (decided 2026-12-24); they can't occur while `questions` is `[]`.

## Log line of a finished application

`GENERATED {company} | {title} | {id} | resume {path} | cover letter {path} | {n} sentence(s) dropped`, then one line per sentence the checks dropped from its letter (`log_generated()`, 2026-12-31). Written as soon as the application is done, not at the end like the skips. To list what a run would send: `grep GENERATED`.

## Skip log

The run's report is its log, not a file: no later run reads a skip (unlike an exclusion, which dedup reads), so it goes to the console. Every skip at `INFO` as `REASON what: detail`. Sourcing's and tracking's `Skip` and `GenerationSkip` share a shape, each with its own reason Enum. A raised `InfrastructureError` doesn't carry the skips; they're logged by the `finally` before it propagates.

## Starting a run — `__main__.py`

From the repository root:

```
python -m runner --limit 1            # every ATS, ranked together; a dry run (the default): no records
python -m runner lever --limit 1      # only that ATS, for a quick test
python -m runner --limit 0            # source, match and rank only, no generation (minutes)
python -m runner --limit 3 --real     # content failures write exclusions
```

Without an ATS it covers every one that has an adapter (`sourcing/source.py`'s `adapters`).

`--limit` (default 1), `--duration` seconds (default 3 h), `--cap` (unused yet), `--real` (opt-in, so a forgotten flag never writes permanent records). It configures logging (`INFO`, timestamp, logger name); `run()` and the other modules only log.

## Files

- `output/` — generated PDFs, git-ignored (personal details).
- `custom_types/` — `GenerationSkip`, `InfrastructureError`.
- Paths are built from `__file__` (`SOURCE_OF_TRUTH_DIR`, `OUTPUT_DIR`), never relative to the working directory.
