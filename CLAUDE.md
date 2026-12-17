# Job-application automation project

- We are designing and building an automated AI agent to apply to jobs for the user, in this repository. `sourcing/` (Greenhouse, Ashby, Lever), `matching/`, `tailoring/` and `tracking/` have working code; the rest is design (see Status).
- **No code.** Do not write, scaffold, or edit any code for this project unless the user explicitly asks for code to be written. Default mode is discussion/design only.
- Act as a rubber duck: help the user think through the design out loud, ask clarifying questions, poke at assumptions and edge cases — don't jump to solutions or implementation.
- This constraint applies to this project only, not to the user's manual cover-letter/resume workflow, which lives in a separate repository with its own conventions.
- **Personal data never enters this repository.** The real profile lives in a git-ignored `source_of_truth/`; the committed `source_of_truth.example/` is a fictional candidate. Generated PDFs (`runner/output/`) and tracking records (`tracking/records/`) are git-ignored too.
- **Working with the user:** when they ask *how* something works, explain — don't write code. "Commit and push" means straight to `main`, never a branch. After any type or signature change, fix the knock-on Pyright errors across the whole project, `tests/` included. READMEs, JSON, manifests and code polish are Claude's to keep current; design decisions are the user's.
- For the design-only folders, a folder existing doesn't mean any implementation exists — check with the user before writing implementation code into any of them (and per the no-code rule above, into the built ones too).

## How the docs are organized

**Each fact about how the project works lives in exactly one place: its module's README.** This file holds only the rules above, the decision log (what was decided, when, and what was rejected), and open questions. When something changes, update the README that owns it and add a dated line to the log — don't restate current behavior here. (Restating it in several places is what made the docs drift apart, 2026-10-07.)

| Topic | Owner |
|---|---|
| Overview, pipeline, deployment, **run lifecycle** (fetch → rank → generate, cap, exclusions, end-of-run report), setup, tech stack | `README.md` |
| Profile store files, deterministic vs. generative answers | `source_of_truth/README.md` |
| Company list, normalized posting shape, stale filter, fetch errors | `sourcing/README.md` |
| Hybrid search, fit facts, threshold, ranking | `matching/README.md` |
| Generation, rendering, one-page rule, cover-letter rules | `tailoring/README.md` (+ `llm/`, `prompts/`, `write/`, `gaps/` READMEs) |
| Which known gaps a letter raises | `tailoring/gaps/README.md` |
| Failure types (content vs. infrastructure) | `tailoring/write/README.md` |
| Application/exclusion records, dedup, file lifecycle | `tracking/README.md` |
| Application Controller, review email, approve/reject links | `review_gate/README.md` |
| Form filling and submission | `form_automation/README.md` |
| The run loop's code: `run()`'s parameters, dry run, generation outcomes | `runner/README.md` |

## Status

- **Built, in use (code, committed):** `source_of_truth/` (data), `sourcing/` (Greenhouse, Ashby, Lever — every v1 ATS), `matching/`, `tailoring/`. Tests in `tests/` (pytest: gap rules, `fit_facts()`) — the user doesn't write tests; Claude writes and maintains them when asked.
- **Built, called by `runner/`:** `tracking/` (`read()` and dedup every run; `write_excluded` in real runs; `write_applied` waits for submission).
- **In progress:** `runner/` — source → dedup → match → rank → generate, with `generate_limit`/`run_duration`, failure outcomes, the skip log and `python -m runner`; successes, re-check and submission not built.
- **Design only (README, no code):** `form_automation/`, `review_gate/`.

## Decision log

Dates are when a decision was made; where a later entry supersedes an earlier one, it says so.

**2026-07-20/21 — scope and deployment**
- v1 targets ATS-backed career pages only. LinkedIn/Glassdoor/JobLeads excluded: login walls, aggressive anti-bot, partner-gated APIs — the highest ToS/account risk. Revisit only as an explicit later phase.
- Local k8s (k3s/minikube-style) on the user's machine, not cloud. One Go binary run as several instances, one per ATS — not per module or job board. The user starts instances manually; not a zero-touch system.
- Review gate is permanent, not "until trusted". Push by email; actions via clickable links, not reply parsing (email clients quote and top-post). Links open a one-tap confirm page, not a bare GET (email scanners prefetch links). Reachable from anywhere in a normal browser: **Cloudflare Tunnel**, not Tailscale (Tailscale needs an app on the phone). Costs a domain (~$10–15/yr, not yet owned); the link is a bearer credential needing token protection. Sent from a dedicated Gmail account. Full generated package shown inline, not summarized or attached — a missed bad generation is worse than a long email. Unanswered at run end defaults to reject.

**2026-07-22 — pipeline and matching**
- Pipeline: `Data -> Hybrid Search -> Application Generator -> Application Controller -> Application API`.
- Review routing is decided by a second LLM (the Controller) checking honesty and relevance — replaces a numeric confidence threshold. Any failure on either check routes to review; a user override list applies on top. Whether it shares the generator's model is undecided.
- Matching is one deterministic `hybrid_search` call per posting — supersedes a two-stage gate. No LLM in the fit decision. Per-instance `job_config` role/location filters are replaced by one shared `preferences.json`; `job_config` is ATS only.
- `source_of_truth` facts are the indexed corpus, one Document per atomic fact; the posting is the query.
- The fused `rrf_score` is used as-is. Considered and declined: carrying a raw semantic-similarity score through fusion (more precise, needed code changes). Accepted: rrf is rank-based, not magnitude-based.
- Soft requirements ("strong communication skills") are dropped, not arbitrated by an LLM.
- Deterministic screening questions (visa, salary, EEO...) come from structured `source_of_truth` fields, never the LLM. No answer caching.

**2026-07-26/27 — tailoring and tracking**
- Output is PDF, written to disk per application. The resume fills a fixed template; the cover letter is rules-based freeform prose. One page is a hard constraint on every generated document.
- Prompt-injection defense is structural (posting text framed as untrusted data), not a detection step; no "injection detected" event.
- `tracking/`: plain JSON files, one per application, keyed by posting id; company+role fallback for reposts with a fresh id, normalized by lowercase + trim only (no fuzzy matching or LLM — "Software Engineer" vs. "…II" must stay distinct). PostgreSQL is a possible future migration, not v1. Must store the full generated text, because disk copies are deleted once an application concludes. Dedup runs right after sourcing, before matching.
- One-page overflow emails the user directly, bypassing the Controller (not a content question); the reply is binary — reject, or approve and continue.

**2026-08-04/05 — rendering**
- Playwright print-to-PDF replaces an earlier LaTeX/`pdflatex` design (never shipped). Rejected: `wkhtmltopdf`/`pdfkit` — unmaintained, old QtWebKit engine, worse page breaks, container pain. The manual workflow at the repo root stays on LaTeX.
- Jinja2 with autoescape, so escaping isn't done by hand per field.
- One page enforced by rendering freely, then counting pages with `pypdf`. Rejected: CSS `overflow: hidden` clipping — it silently truncates.
- The generator consumes matching's fact dicts directly — supersedes resolving ids back to source records.
- Typed `WriteError` results instead of bare `None`; no retries for any failure.

**2026-09-30 — first live runs and code review**
- Known gaps bypass search ("option (b)"): all four gaps once scored below the cutoff, so the letter's gaps paragraph depended on search ranking. Search still decides fit.
- **A gap is raised only if the posting asks for what it's missing** — supersedes "gaps paragraph structurally required, never optional". Decided in plain code before the LLM (the 7B misapplied the rules about half the time). Tried and replaced the same day: a `gap_decisions` field where the model judged each rule itself. Considered and not chosen: post-LLM banned-phrase checks.
- Default model `qwen2.5:14b` (the 7B ignored prompt-only honesty rules). Slow is accepted (~1 h per application). `num_ctx` 16384 — Ollama's default 4096 silently dropped most of the prompt, including the job posting, which is why a letter once invented the company name. JSON-schema-constrained output.
- Matching: token-window chunking (the embedding model silently truncated past 256 tokens); JSON punctuation dropped from BM25.

**2026-10-06/07 — sourcing design, run lifecycle, three external reviews**
- ATS APIs are per-company, so instances poll a hand-maintained JSON company list (`{ats, board, enabled, note}`); automatic discovery deferred (search-engine scraping has LinkedIn's ToS/fragility problems). `board` is the slug, `company` always the display name.
- Normalized posting has no `requirements` field — rules scan description lines instead (heading-guessing fails silently). `raw` ATS response stored but never read; consumers go through `posting_content()`.
- Sourcing's only filter: postings older than 30 days, reported. Boards and postings that fail are skipped and reported; the pipeline never edits the company list.
- **Goal: the best-matching 10–50 applications a week, not every job.** So: rank matches by fit-fact count (ties: newest posting, then id), cap runs by *submitted* applications, one fetch per run, Python owns the run loop (Go passes `{ats, run_duration, application_cap}`).
- Failed or rejected postings never come back: permanent exclusion records in `tracking/`. **Only content failures exclude** (bad output, prompt/output too long, Controller or user rejection — *the Controller part superseded 2026-10-08: a failed check routes to review, only the user's reject excludes*); infrastructure failures stop the run and the posting comes back. Timed-out reviews and unanswered overflows aren't exclusions.
- Matching made deterministic (tie-breaking), uncapped, and stricter about what counts as fit (gap, screening, education and logistics facts excluded). Threshold history: 0.026 → 0.028 (07-22) → 0.029 (09-30) → **0.028 with a minimum of 5 fit facts** (10-07).
- LLM calls serialized service-wide, with the timeout starting only when a call runs. Duplicates re-checked just before submit. Filenames encode ids reversibly. Untrusted text escaped so it can't close prompt tags.
- Docs restructured: current behavior only in module READMEs, history only here.
- Fourth review: the visa rule reads a region on either side of "remote" (it missed "US - Remote"); the years rule only counts requirement-shaped lines ("12 years old" no longer counts); the degree rule doesn't read `location` (state codes); Turkey exempts the visa gap only as the sole location; the resume and cover letter drop exactly the facts matching doesn't count as fit — one shared definition (`is_fit_fact`), not two lists.
- Cover-letter design (implemented): code writes the opening sentence, the closing and the gaps paragraph — the last from `known-gaps.json`'s new `text` field, word for word (each gap's old `phrasing` split into `text` and `guidance`; drafted by Claude, approved by the user). The model writes only the "why", the experience, and at most one stack-specific gap sentence. The resume summary starts from the user's own `profile.summary`. New system-prompt rule: the posting's wording describes the job, never the candidate. Reason: in the 14B run every code-decided part came out right and every open slot drifted to genre filler or upgraded claims.

- Fifth review: "yrs" and years in the title count; office attendance stated anywhere in the posting raises the visa gap even when the location says "Remote"; "Istanbul or Remote" doesn't raise it; company-history years lines still raise the experience gap but are no longer quoted to the model as requirements; "high school diploma" and "MA or remote" no longer count as degrees. Template links get a scheme added when missing; form field ids compared as strings. The system prompt's "name the mismatch" rule is scoped to form answers; the gaps' `guidance` is no longer sent to the model (its example sentence could be copied). Noted with the review: keyword rules over free text won't converge by patching imagined phrasings — next evidence should come from real postings (the Greenhouse adapter) and the user's tests.

- Process change after the sixth review: verified gap cases frozen into `tests/` (pytest), open findings triaged by harm in `BACKLOG.md` (FIX NOW / BEFORE SOURCING / LATER); a finding counts only with a failing test, a fix only if all tests pass. First FIX NOW items fixed: lowest-ranked facts are trimmed to fit the prompt budget (it had made the best matches `PROMPT_TOO_LONG` → excluded); an office outside Turkey overrides the Turkey exemption; months count as experience.

**2026-10-08 — review_gate design**
- Honesty check: a deterministic code check first — technology named in model-written text but absent from the facts the model was given is flagged — then an LLM only for what code can't decide (relevance, non-technology claims). Vocabulary built automatically. Rejected: one LLM judging the whole output; the model listing claims with supporting facts. See `review_gate/README.md`.
- Refined the same day: the code check flags any *name-like* word (by shape: capitalized mid-sentence, mixed case, dotted, all caps) not found in the given facts — an automatic technology list isn't possible without a dictionary, and the invented words came from the posting. Checks the resume and the letter's `experience`/`stack_gap`, not `why` (it may name the job's own stack). A flag routes to the user's review, never to an exclusion.
- The LLM half of the Controller runs on the same `qwen2.5:14b`, every application (~15 min more each, ~75 total) — settles "same model or separate". Rejected: a smaller model (unknown reliability); no LLM check in v1 with the user reviewing every application.
- The LLM check is sentence by sentence: supported or not, with a verbatim quote from the facts that code verifies (no quote match = unsupported); relevance is one yes/no per application; skipped when the name check already flagged the application. Which sentences need evidence is decided by section in code (resume, letter `experience`/`stack_gap`, form answers — all of them; the letter's `why` only gets the relevance check), not by the model labelling claims vs. motivation.
- The Controller never rejects or excludes on its own: every failed check (name check, unsupported sentence, relevance) routes to the user's review; only the user's explicit reject writes an exclusion. Supersedes "Controller rejection" as an exclusion trigger (2026-10-07).
- Override list: a hand-maintained JSON file in `review_gate/` with entries matching on company (exact display name) and/or a title word, each with a note shown as the review reason; a match forces review even when every check passes. Never written by the pipeline.

**2026-10-08 — source_of_truth accuracy pass** (external check against the eight project repos at HEAD)
- Corrected drift in BlightSanest (pgvector deferred to v2, phase status, TypeConverter test count, roadmap markers, health predecessor), Reargs (tests don't run in CI), MRI Read (qwen2.5:14b synthesis default), pub/sub dates (Nov 2025 – Feb 2026, revisited Jul 2026) and the triage agent's rebuild rule.
- Skills list only claims what's in code: gRPC dropped, `PostgreSQL (pgvector)` → `PostgreSQL`, AWS → `S3, Bedrock`. Lesson count → "2,000+" (two files disagreed).
- "AI-assisted" labels removed: the user uses AI daily as a tool and owns all work in their repos equally. The "experimental, not a skill I can speak to in depth" qualifiers stay — they're about depth, not authorship.
- Fixture margin dropped from 3 to 2 fit facts on both sides; threshold unchanged.

**2026-10-13 — generator honesty is a tailoring problem**
- The Nordbridge rerun still invented React and inflated claims (see `BACKLOG.md`). Fixing it belongs in `tailoring/` — still in progress — and the user works on that code directly rather than through sessions here; expect drastic changes there. Supersedes "building `review_gate/` closes the FIX NOW item" (2026-10-08): `review_gate/` stays the last check before submission, not the fix.
- First changes in `tailoring/` (by the user): the cover-letter prompt and schema extend the attribution rule to `why` and summary sentences and ban strengthening words; the years rule accepts hyphenated forms ("3-year", "18-month"); an empty Ollama response is an `OllamaError` (infrastructure).
- Review of those changes: a figure attached to a degree ("4-year degree") isn't a years figure — the hyphen change had made "4-year degree or equivalent experience" raise and quote the experience gap. Chosen over raising it without quoting it: "equivalent experience" there stands in for the degree. `fit_facts()` returns the full list when not even one fact fits, so the call fails as `PROMPT_TOO_LONG` instead of being sent with no facts. Cover-letter prompt: `experience` limited to project-by-project sentences (no stack summaries), `stack_gap` told to state what the facts show, with no years, never the requirement negated. Not yet checked against a 14B run.

**2026-10-14 — tailoring done for now; sourcing next**
- 14B Nordbridge rerun (47 min: resume 26, letter 21): both one page, the 10-13 inventions gone. Left open in `BACKLOG.md`: a false `stack_gap` ("not worked with TypeScript or Express"), matching missing the Health-records project, gRPC in `profile.json`'s BlightSanest `stack`, a summary distortion.
- **One clean-enough pass is the bar; `tailoring/` is marked built, in use, and `sourcing/` is next.** The user's call: the generator won't be perfect, and the open findings do no harm until anything can be submitted. Considered and declined: fixing the prompt and rerunning before moving on; several runs across fixtures before calling it done.
- Docs consistency pass: stale references fixed (Controller "rejecting" in `tracking/`, `hybrid_search(...)` as matching's entry point, the Controller as a "distinct" LLM, form_automation reading `source_of_truth/` itself, sourcing sharing code with TypeScript), plus `constants.py`'s calibration comment (9/10/7 and 3, 2-fact margin — matching the 10-08 re-check).
- `BACKLOG.md`'s BEFORE SOURCING tier dropped (empty, and sourcing is now being built); two tiers left, FIX NOW and LATER.

**2026-10-20 — normalized posting keys**
- Every posting has every key; `None` means the ATS didn't provide it, a missing key is an adapter bug. Required: `id`, `ats`, `board`, `company`, `title`, `location`, `description`, `url`, `posted_at`, `raw` — `None` skips and reports the posting. Optional: `employment_type` (`None` for Greenhouse), `workplace_type` (stays `"unknown"`). No placeholder values.
- Structure: `fetch/` holds one adapter per ATS (all ATS knowledge there), `normalize/` only shared cleanup, `serve/` removed (the TypeScript handoff is designed with `form_automation/`). Each step returns results plus skips; the runner joins them, no collector object.
- Greenhouse (checked against coinbase and gitlab): `company` from `company_name`, skipped if missing — no slug fallback; `posted_at` from `first_published`, not `updated_at` (bulk edits make old postings look fresh); one job posted in several locations stays several postings, deduped on company + `internal_job_id`.

**2026-10-21 — Greenhouse adapter shape**
- Adapter = pure reshape (parsed JSON → postings + skips) plus a thin fetch, so tests use a saved response (`tests/fixtures/greenhouse/gitlab_jobs.json`, the whole board) with no network.
- Greenhouse's HTML-unescaping happens in the adapter (ATS-specific); tag stripping in normalize (shared).
- `posted_at` is a timezone-aware `datetime` parsed by the adapter — ISO strings with differing offsets don't compare correctly as text, and date formats differ by ATS (Lever: epoch ms).
- New optional field `requisition_key` (Greenhouse: `internal_job_id`, `None` when the ATS has none) carries the dedup key, since `raw` is never read.

**2026-10-22 — posting and skip types**
- `Posting` is a `TypedDict` in `sourcing/custom_types/posting.py` — no churn for consumers reading dicts. Rejected: a dataclass/pydantic model (consumers would move to attribute access); two types, adapter output vs. after normalize (the user saw no benefit). Required fields typed `str | None`; `""` for missing values rejected — `None` stays "not provided".
- `Skip` is a `TypedDict` too, carrying `what`, `reason` (`SkipReason` Enum) and `detail`. Enum over free text so the runner groups the report exactly, not by matching words. No `step` field — each reason maps to one step, so it would duplicate the reason. Reshape returns only `list[Posting]` (supersedes "postings + skips", 10-21): per-job problems become `None` for normalize to skip, and a broken response is fetch's `FETCH_FAILED`. Rejected: an always-empty skips list for a uniform signature; logging in reshape (nothing to log).
- One fetch + reshape pair per ATS, in `fetch/{ats}/` (`fetch/` name kept; `adapters/` considered). Considered and dropped by the user: one shared reshape taking a per-ATS mapping function — the function would just be the per-ATS reshaper. Common code gets extracted only if later adapters actually share some.
- Per-ATS response types (`GreenhousePosting`) live in `custom_types/posting.py` with the shared types — supersedes "all ATS knowledge in the adapter" for types; logic stays in `fetch/`. Greenhouse's docs omit `company_name`/`first_published` from the list endpoint's example, though every real post has them; no change, since their absence would surface as `MISSING_FIELD` skips.
- Greenhouse `reshape()` written (by the user): `.get()` per field, transforms only on present values, `parse_time()` catching `ValueError`. Open in `BACKLOG.md`: a date without an offset parses as naive. Briefly considered and withdrawn the same day: dropping skips, dedup and the 10-07 goal for "apply to as many as possible" — the user kept filtering and a clean process.

**2026-10-23 / 11-14 — Greenhouse fetch**
- Fetch is `async` with `httpx.AsyncClient` (already a pinned dependency, as in `tailoring/llm/`): a synchronous fetch would block the shared service for the whole run's boards and pauses.
- `GreenhousePosting` now matches the real Greenhouse job (nested `location`, no `raw` key); fetch passes jobs through untouched and reshape picks the fields — supersedes fetch flattening `location` and attaching `raw` (10-22), and the separate "pick" function agreed 10-23. Reshape wraps the job as `raw = {"greenhouse": job}` for now; the user will settle `raw`'s shape when adding other ATSs (README left at "the untouched job object" by the user's choice). Verified on the gitlab fixture: 232 postings, only `employment_type` `None`.
- Tests deferred by the user ("not now"), not dropped.
- Greenhouse `fetch(board)` written (by the user): `raise_for_status()`, then a plain `if` that the body is a dict with a `jobs` list (not `assert` — stripped under `python -O`, and the response is outside data, not an invariant); `httpx.HTTPError` and `ValueError` caught by name, each returning a `FETCH_FAILED` skip. URL builders in `sourcing/constants/urls.py`. Verified live: gitlab → 251 jobs → 251 postings; a nonexistent board → `FETCH_FAILED`.
- Normalize started (by the user, 11-15): returns `tuple[list[Posting], list[Skip]]`; `MISSING_FIELD` check against `REQUIRED_FIELDS`. Still open: the `MISSING_KEY` check (`Posting.__required_keys__ - post.keys()`, before indexing), the skip's `what`/`detail` (currently placeholders), HTML → text (built-in `html.parser` vs. `beautifulsoup4`, undecided), the stale filter.
- Normalize finished (11-20): `MISSING_KEY` kept separate from `MISSING_FIELD` (the user's choice, for the extra information — an adapter bug vs. missing ATS data). HTML → text with `beautifulsoup4` (`html.parser`, newline separator). A `posted_at` without a timezone is skipped as `MISSING_FIELD`, not assumed UTC — resolves the `BACKLOG.md` naive-date item. Type-checker-only guards (`or " "`, `is not None`) kept where Pyright can't follow the `REQUIRED_FIELDS` check. Verified live: gitlab 246 → 114 kept, 132 `STALE`. The 10-21 gitlab fixture is now entirely stale — tests will need a fixed "now".
- Company list written as `sourcing/companies.json` (by Claude, at the user's request — hand-typed JSON risks typos). All 11 starter boards fetched live first: 9 return jobs (kept 8–167 each after the stale filter); doctolib fails (http error) and getyourguide has an empty Greenhouse board — both turned out to be on Ashby (Lever 404s for both), so they're listed as `ashby`, disabled until an Ashby adapter exists.
- `source(ats)` written (by the user, 11-20) in `sourcing/source.py`: an `adapters` dict in that file (moved there from `constants/`), `ValueError` for an unknown ATS (not caught inside `source()` — a misconfigured instance should stop the run, not end it quietly with nothing), a failed board's `Skip` then `continue`, `companies.json` re-read per call, `await asyncio.sleep(1.5)` between boards. Verified live: 595 postings from 9 boards in 8 s on a normal connection.
- Timeout: httpx's 5 s default kept (the user's call). On 2026-11-20's slow network a connect took ~36 s and 8 of 9 boards failed as `FETCH_FAILED`; accepted — they come back next run. Considered: `timeout=60`.
- **Sourcing marked built for Greenhouse.** Next adapter: Ashby (doctolib, getyourguide), before Lever.

**2026-11-29 — Ashby adapter**
- Ashby's posting API (`api.ashbyhq.com/posting-api/job-board/{board}`) sends no company name. `companies.json` gains an optional `company` field, filled only for ATSs without a name in the API (Ashby) — typed once by the user, so the 10-20 rule ("no slug fallback") holds. Rejected: reading the name from Ashby's public board page (`jobs.ashbyhq.com/{board}` has it, but it's HTML, not an API — one more request per board and breaks on a redesign); `company = None` (every Ashby post would be skipped). `AshbyPosting` keeps Ashby's camelCase keys (a `TypedDict` must match the data). `secondaryLocations` left out for now (6 of 219 posts, all same-country). `isRemote` ignored — it's `true` on Hybrid posts; `workplaceType` used instead.
- Reshape takes the whole `companies.json` entry, not the board slug (12-01), so Ashby can read `company`; Greenhouse's reshape changed only its first parameter. Rejected: an optional `company` argument (the user: "sloppy"); Ashby's reshape re-reading `companies.json` itself (reshape would stop being pure, and the file would be read twice). A malformed entry raises `ValueError` (config error, like an unknown ATS). `source()` passes over other-ATS and disabled entries silently — reporting them as "malformed" was noise on every run.
- `parse_time()` moved to `sourcing/helpers/helpers.py`, shared by both adapters. Greenhouse's `raw` is now the bare job object, like Ashby's — supersedes the `{"greenhouse": job}` wrapper (10-23); matches the README.
- `workplaceType` mapped by a dict typed `dict[str, Literal[...]]` with an `"unknown"` default — a first version compared against lowercase values and silently made all 89 posts `unknown`.
- **Ashby adapter built.** Live: 89 postings (doctolib 62, getyourguide 27); with Greenhouse's 551, 640 across 11 companies. Both Ashby entries enabled. Ashby's reshape no longer `html.unescape`s its already-real HTML (fixed by the user the same day).
- **Workday dropped from v1** (the user's call): no public job API, so Lever is the only adapter left. Supersedes "Workday last" (10-20).
- Lever companies added to `companies.json` (12-01, by Claude at the user's request; all `enabled: false` until a Lever adapter exists): spotify, palantir, contentsquare, doctrine, malt, blablacar, swile — 7 of 25 probed European tech slugs had a Lever board. Kept by the user despite Palantir (mostly US, government/defense) and Swile (nothing fresh). Lever's API sends no company name (filled via `company`, as for Ashby), dates are epoch ms (`createdAt` — `parse_time()` won't fit), `workplaceType` is already lowercase.

**2026-12-02 — Lever adapter**
- `api.lever.co/v0/postings/{board}?mode=json`; bare-list response. Fetch's first version reported an empty board as `FETCH_FAILED` — dropped: no openings isn't a failure (Greenhouse and Ashby return an empty list too).
- `description` = `descriptionPlain` + each of `lists` (heading + `<li>` items), `None` when neither exists. Reason: the requirements live in `lists` (196 of 210 posts; on a Spotify post ~1,000 chars of description vs ~3,900 in lists); `descriptionPlain` alone would hide them from matching and the gap rules. `additional` (benefits) left out, which also keeps benefit-line years out of the experience rule.
- `parse_epoch()` added to `helpers/` for `createdAt` (epoch ms → UTC-aware `datetime`, `None` in → `None` out). Fixed during review: a missing division by 1000 (crashed on year 57,487), a naive result (every post would have been skipped), a `0` default (a missing date became 1970 and would have been reported as stale, not missing), and `null` values getting past `.get(key, default)` defaults. A non-number `createdAt` is left uncaught (the user's call: Lever always sends a number).
- `workplaceType` mapped through a dict with an `unknown` default, though Lever's values already match — guards `null` and unexpected values. The first `LeverPosting` had `"on-site"`; real data says `"onsite"`.
- **Lever adapter built; sourcing covers every v1 ATS.** Live: 70 postings from 7 boards; with Greenhouse 574 and Ashby 85, 729 across 18 companies. Lever's slow whole-board responses (doctrine: 40 s) time out under httpx's 5 s default — 1–2 Lever boards per run; the timeout stays a user decision.
- Docs pass with it: the README's `Skip` examples now match normalize's actual `what`/`detail` texts ("skipping post {id}", "missing fields: …", "post is more than 30 days old"); `company`'s source, `posted_at` per ATS, and the per-ATS types brought up to date.

**2026-12-03 — title filter in matching**
- First live end-to-end check (12-02, sourcing → matching on 708 real postings; stage 2, generation, stopped by the user as unneeded): the pieces work together, but 423 passed, sales/consulting included — company boilerplate (GitLab 95/97, Celonis 100/100) matched the candidate's tech facts. The user's concern: only non-tech jobs passing (not volume, not location).
- Fix: a title check in `evaluate_posting()`, after building the documents, before `HybridSearch` (the user's placement — keeps "one call per posting decides fit", and fit stays in matching, not sourcing or the runner). `title_preferences` `{include, exclude}` at the top level of `preferences.json` (beside `"preferences"`, so never indexed as a fact); lists written by Claude from 505 live titles at the user's request. Whole-word, case-insensitive regex; empty list or missing key = skip (the user's call, over raising); rejected postings return every usual key plus `rejected_by: "title_preferences"`, searched ones `rejected_by: None`. Renamed from `title_rule` — the user: it's a preference, not a rule. Rejected: raising the threshold (boilerplate hits good and bad postings alike); scoring the title separately (another score to calibrate).
- Wiring (by the user): `_preference_documents` → `(docs, TitlePreferences | None)`, `build_source_of_truth_documents` → a tuple (only caller: `evaluate_posting`), `TitlePreferences` `TypedDict` in `matching/custom_types/`. Fixed in review: swapped `re.search` arguments (every title failed), an inverted exclude test, empty lists building a match-everything `\b()\b`, `return {}` (callers would `KeyError`), a `+=` that added the tuple's parts as list items.
- Live result: 751 → 69 titles → 64 pass, all engineering roles; matching 202 s → 14 s. New evidence for the open threshold question: two clear fits (GetYourGuide backend SE) now fail at 4 fit facts.
- Pre-existing, unrelated: Pyright flags `matching/semantic_index/semantic_index.py:40` (`Tensor` vs `ndarray` return type); present at HEAD before this change.

**2026-12-05 — tracking started**
- Records and exclusions share one folder, `tracking/records/` (git-ignored), told apart by `kind`; local for v1 (a k8s volume later — a pod's filesystem doesn't survive restarts).
- All three dedup checks kept (id, company + title, company + requisition), as three key sets built once per run. Considered and rejected: keying files by company + title instead of id (misses a title edited on a live posting); one key from all four fields (matches only when all agree — an AND where dedup needs an OR).
- `ExclusionReason` Enum: tailoring's four content failures by name, plus `USER_REJECTED`; tracking doesn't import tailoring. Tracking has its own `SkipReason`, not sourcing's.
- A malformed record raises instead of being skipped (own state, not outside data). `read()` only validates and types; lowercase + trim belongs to dedup.

**2026-12-08 — tracking read() done, dedup started**
- `read()` builds typed records: `reason` → `ExclusionReason` only when not `None`; a bad or timezone-less date is a malformed record naming the file (a naive date would otherwise fail later, comparing against aware ones).
- `dedup(posts, records)` takes records as a parameter (pure, testable without files) and imports sourcing's `Posting` — the data it receives — rather than copying it; tracking still defines its own `Record`/`ExclusionReason`.
- First dedup version (by the user) committed with known bugs, found by a five-posting run: title and requisition keys without company, `None` requisition keys matching each other (dropped every Lever/Ashby posting once one record existed), no lowercase + trim. Undecided: dropping duplicates within the same run (option A, recommended — kept postings' keys added to the sets) vs. leaving it to the runner.

**2026-12-09 — tracking dedup built**
- Fixed the 12-08 bugs: company in the title and requisition keys, `None` requisition keys neither added nor checked (an earlier fix raised on them, which would have stopped every Lever/Ashby run), a missing `continue` that left a posting both skipped and kept. Invariant used to check it: every posting lands in exactly one of kept/skips.
- **Option A chosen** (the user): kept postings add their keys to the sets, so a job seen again in the same run is dropped. Rejected: leaving within-run duplicates to the runner (each copy would cost matching and ~1 h of generation).
- `normalize_string` = casefold + collapse whitespace. Rejected: NFKD + ASCII-ignore (the user's first version) — it deletes characters without an ASCII base, so Turkish `ı` vanished and Japanese/Cyrillic titles became `""`, colliding with each other.
- Live Greenhouse run: 555 → 420 kept with no records; a hand-written record (fake id, title upper-cased and padded) caught its posting by title. 59 of the within-run drops were same-title openings with different requisition keys — the company + title check merges them by design; kept for v1.

**2026-12-09/10 — tracking write/ built**
- Two functions, `write_applied(post)` and `write_excluded(post, reason)` (the user's choice), building the record themselves: `kind` derived from `reason`, `date` = now in UTC. Rejected: one `write(record)` trusting its caller; a separate `kind`/`applied` argument (could disagree with `reason` — two intermediate versions had one). Caught in review: `date` taken from the posting's `posted_at` (would have passed every check silently).
- Never overwrite (the user's call): an existing record raises `FileExistsError`. Temporary file in `records/`, then `os.replace` (the user's call) — a half-written record would stop every later run. `.tmp` suffix so `read()` never globs a leftover.
- JSON via `json.dumps(default=to_json)` (the user's suggestion) over converting fields by hand. Rejected: `class ExclusionReason(str, Enum)` (would make the Enum equal its string, hiding the mix-up `read()` once had).
- Built module by module (the user): `write/` written before the runner and tested with made-up data; to be tested again once the runner calls it. `write_file`'s saving part written by Claude at the user's request.

**2026-12-15 — runner started; `Posting` typed through the pipeline**
- `runner/` as its own top-level module in the Python service (proposed by Claude, accepted) — the only module importing all the others. Rejected: a single `run.py` (will grow); inside an existing module (would make it depend on everything).
- matching and tailoring take sourcing's `Posting` instead of `dict` (the user's choice over `Mapping[str, Any]`, which accepts anything and checks nothing). Surfaced a missing `None` guard on `title` in `evaluate_posting` (raises, like dedup). `posting_content` reads fields with `.get()` — its field list still names `requirements`/`nice_to_have` for the old-shape fixtures. The gap tests' partial postings go through `cast(Posting, ...)`. New `MatchResult` `TypedDict` for `evaluate_posting`'s return (asked by the user) — immediately caught a runner bug unpacking results without their postings.
- **The user doesn't write tests** — supersedes the long-standing note that `tests/` were the user's to write; Claude writes and maintains them when asked, and keeps typing across `agent/` (tests included) up to date after any type change.
- Dry runs: a separate `generate_limit`, counting every `generate()` attempt whatever its outcome (rejected: counting generated applications against `application_cap`; `run_duration` alone). `dry_run: bool` is its own parameter (the user's choice over deriving it from "no submitter yet"). A dry run writes no records — content failures are reported as "would exclude", like skips (rejected: writing exclusions as usual — a prompt bug during development would permanently exclude the best postings).
- Review fixes in the user's runner: `generate()` not awaited (would have generated nothing, silently), `known_gaps` passed as the whole file's dict, `SOURCE_OF_TRUTH_DIR` one level off twice, `"./output"` relative to the working directory, no `id` tie-breaker. Limits, the duration check and the tie-breaker written by Claude at the user's request; checked with fake postings (ranking d, c, a; limit 3 stopped the loop).

**2026-12-16 — runner outcomes and skip log**
- Generation failures become a `GenerationSkip` (`what`, `reason`, `detail`), `reason` being tailoring's `WriteError` — no runner Enum copying tailoring's list, no outcome field (follows from the reason, as `step` was dropped from `Skip` 10-22). Written by Claude at the user's request.
- **Infrastructure failures raise `InfrastructureError`** (message + `.reason`) — the user's call, treating them as fatal; first `return`, then an exception so the caller can tell. Rejected: `break` (Claude's suggestion, to keep logging after the loop), re-raising tailoring's own exceptions (already converted by `generate()`), `RuntimeError` (indistinguishable).
- `failed_step()` extracted from three copied branches (the user asked for it, having first asked for none).
- **Skips are logged, not written to a file** (the user): no later run reads a skip, unlike an exclusion. `INFO` level (the user briefly chose `WARNING`, then went back), in a `finally` so a fatal run still logs. Rejected: a per-run JSON report in `runner/reports/` (Claude's suggestion).
- Review fixes: `write_excluded` ran for every failure — in dry runs too, and raised `KeyError` on `OVERFLOW` and infrastructure failures; now `not dry_run and error in CONTENT_FAILURES`. Checked with fake postings in both modes.
- `runner/__main__.py` written by Claude to run the first live dry run: dry run by default, `--real` to write exclusions; configures logging (modules only log).

**2026-12-16 — moved to its own public repository**
- The project moved out of the user's GitHub profile repository (where it lived as `agent/`) into its own public repository, as a showcase project. History kept, minus personal data: every commit's `source_of_truth/`, `.claude/`, and the old LaTeX templates (`tailoring/resume_template.tex`, `cover_template.tex` — they hard-coded the user's name, phone, email, city and links) were removed with `git subtree split` + `filter-branch`; one faculty name in a code comment and a commit message replaced. Checked by searching every file version and commit message for the profile's identifying strings. Commit hashes in this log before this entry refer to the old repository. Rejected: a fresh start without history (the user wanted the history).
- `source_of_truth.example/` holds a fictional candidate in the same format (written by Claude). The code picks the profile folder from `SOURCE_OF_TRUTH_DIR`, else `source_of_truth/` if present, else the example; tests always use the example, so they behave the same on every machine.
- v1 runs as **one Docker container** for hours (the user) — supersedes local k8s (2026-07-20) for v1. One runner process covering **every ATS, ranked together** (the user's choice over one ATS per run), Ollama on the host. Several parallel instances rejected for v1: one CPU model serializes generation anyway, and tracking assumes a single writing process. Go deferred until `form_automation/` needs a bridge to TypeScript.

**2026-12-16 — first live dry run (sourcing → generation)**
- `python -m runner greenhouse --limit 1`, 82.5 min, exit 0: no `FETCH_FAILED`; skips logged 1,047 `STALE`, 83 `DUPLICATE_TITLE`, 18 `DUPLICATE_REQUISITION`; 31 postings got a full search; top-ranked GitLab "Senior Backend Engineer, GitLab Orbit" (Remote, UK); resume 49 min, letter 31 min, both one page; 0 tracking records (dry run). Every module ran together on real data for the first time.
- Code-written parts correct: opening sentence, experience gap, visa gap (the "Remote, United Kingdom" location raises it, per the fourth review's region rule).
- **The generator invented technologies again** (logged in `BACKLOG.md`): the resume's skills list Rust, Ruby, ClickHouse and NATS JetStream — in no fact — and the letter claims BlightSanest is being extended to Rust. The posting is Rust-first. `review_gate/`'s name check (designed 2026-10-08) would have flagged all four: the first real evidence for building it.
- Prompt-budget trimming dropped four facts for this posting (MRI Read, Reargs, Health-records RAG API, the Boot.dev certification) — GitLab postings are long.
- Noise seen in the log: the missing `projects-detail.json` entry warns once per posting, and the embedding model checks Hugging Face online every run (`HF_HUB_OFFLINE=1` once cached — needed for the Docker image anyway).

**2026-12-17 — docs brought up to the standalone repository**
- Module READMEs updated to the 12-16 decisions: one Docker container and one runner (no k8s, no Go instances per ATS; Go only as a possible `form_automation/` bridge), single-writer `tracking/`, `OLLAMA_HOST` pointing at the host from the container. Leftover `agent/` names (README title, comments, `.gitignore`) replaced; the root README links the GitHub repository's `main` branch. `pyproject.toml`'s package renamed `agent-python-service` → `job-application-agent`, with `[project.urls]` (reinstall: `pip install -e . --no-deps`). "Tests are the user's to write" corrected in `tailoring/` READMEs (superseded 12-15).

**2026-12-17 — resume facts written by code; model switch after**
- Resume "fix 1" (the user, after outside feedback): the model only *chooses* — which projects (from the real project names only), their order, the summary — and code fills each project's tech, dates, description, bullets and repo, and the skills list, from `profile.json`. Same reasoning as the 10-07 cover-letter split: code-written parts came out right, open slots drifted; the 12-16 invented skills (Rust, Ruby, ClickHouse, NATS) all came through the model-written skills list. Open details: enum-constrained names vs. a check after; projects limited to `matching_facts` or all; skills fixed or chosen from the real list; fixed bullets or a pool; what happens to the summary.
- **Then switch to Qwen3 30B-A3B (Instruct)** — after the fixes, one change at a time, compared on the same postings as the post-fix 14B. **The fixes stay regardless of the model** (the user): structural, not model-dependent. Things to check with the switch: RAM (~19 GB Q4 weights + context on a 30 GB machine), the non-thinking Instruct build, `MIN_CHARS_PER_TOKEN` against Qwen3's tokenizer, the Controller's model (decided 10-08 as "the same" model), docs' time estimates.

## Open questions

- **`review_gate/`** — designed 2026-10-08 (see `review_gate/README.md`), not built. No longer the fix for `BACKLOG.md`'s FIX NOW item (2026-10-13). The 12-16 dry run's invented technologies are what its name check catches; Claude proposed building it next, not yet decided by the user.
- **Next steps proposed (12-16), in order:** a log line for successful generations; sourcing every ATS in one run, ranked together; `review_gate/`; the Dockerfile (Ollama on the host, `source_of_truth/`, `tracking/records/`, `runner/output/` mounted); `form_automation/` last.
- **Form-answers call** has never run at 14B; first real exercise when `form_automation/` supplies questions.
- **Fixtures** still use the old shape with `requirements` lists; move them to the normalized shape, then recalibrate — on real postings now that all three adapters exist. Since the title check (12-03), the minimum of 5 fit facts rejects some clear fits (GetYourGuide backend SE at 4).
- **`projects-detail.json`** has no entry for Message Notification Router (user to write).
- **Domain** for the Cloudflare Tunnel isn't registered yet.
- **Dedup's company + title key never expires and merges separate same-title openings** (59 of 555 in the 12-09 live run): one application per company + title, ever. Fine for v1; revisit if it drops postings the user wanted. Which copy is kept is sourcing's order, not a location preference.
