# sourcing

Pulls job listings from ATS-backed career pages (Greenhouse, Ashby, Lever) — v1 scope; LinkedIn/Glassdoor/JobLeads are excluded. Per-ATS adapters. `form_automation/` (TypeScript) needs to know the same ATS's structure, but can't share this Python code — only what's learned about each ATS.

**Language: Python** — an internal module of the shared Python service (see `../README.md`). A run fetches once, at the start (see `../README.md`'s Run lifecycle).

## Company list

ATS public APIs are per-company — Greenhouse `boards/{board}/jobs`, Lever `postings/{board}`, Ashby `job-board/{board}` — so there's no feed of every job on an ATS. (Workday has no public API at all, so it's out of v1.) A run polls a hand-kept list of companies.

The list is hand-maintained, in `companies.json` in this folder, one file for every ATS (`source(ats)` reads the entries for the ATS it's given):

```json
[
  { "ats": "greenhouse", "board": "acme", "enabled": true, "note": "Go backend, remote EU" },
  { "ats": "ashby", "board": "doctolib", "company": "Doctolib", "enabled": true, "note": "" }
]
```

- `board` — the board name from the ATS URL (e.g. `boards.greenhouse.io/acme`).
- `enabled: false` — pauses a company without deleting the entry.
- `note` — a reminder for the user; the pipeline ignores it.
- `company` — the display name, **only for ATSs whose API doesn't send one** (Ashby, Lever). Typed by the user once per board, so it's a real name, not a guess from the slug. Where the ATS does send a name (Greenhouse: each job's `company_name`), that's used and the field is left out. A posting that ends up without a name is skipped and reported — the board slug is never used as a name.

The pipeline never writes to this file. Automatic company discovery is a deferred later phase.

## Structure

- **`source.py`** — the module's entry point: `async source(ats) -> (list[Posting], list[Skip])`. Raises `ValueError` for an ATS with no adapter (a setup mistake, so the run stops loudly). Otherwise reads `companies.json` on every call (edits apply on the next run without restarting the service), keeps the enabled entries for that ATS (other ATSs' and disabled entries are passed over silently — they aren't errors), and for each runs that ATS's fetch(`board`) → reshape(`entry`, jobs) → shared normalize, picked from an `adapters` dict keyed by ATS name. A board whose fetch fails adds its `Skip` and moves on; the run never stops for one board.
- **`fetch/`** — one adapter per ATS, in its own subfolder (`fetch/greenhouse/`, `fetch/ashby/`, `fetch/lever/`); all of that ATS's logic lives there and nowhere else (its response type lives with the other types, below). Each adapter is two functions: a thin **fetch** (the HTTP call and JSON parsing; a failed request or a broken response — invalid JSON, no job list — is a `FETCH_FAILED` skip for the board) and a pure **reshape** (the `companies.json` entry + the ATS's job list → `list[Posting]`, nothing else — the whole entry, so an adapter can read `company` where its ATS doesn't send one, and no reshape ever opens the file itself; fetch unwraps the response, so reshape never sees ATS wrappers like Greenhouse's `meta`). An entry missing what reshape needs (`board`; `company` for Ashby and Lever) raises `ValueError` — `companies.json` is the user's own config, so a mistake there stops the run instead of quietly yielding no jobs. Reshape loops over the jobs and never skips or raises on bad job data: a missing key, a `None`, or a value it can't parse becomes `None` (read with `.get()`, transformed only when present, a third-party parse error caught by name), and normalize skips and reports the posting. Reshape does no I/O, so tests feed it a saved response (`tests/fixtures/greenhouse/gitlab_jobs.json`).
- **`normalize/`** — shared cleanup, no per-ATS code. Per posting, in order, each failure skipping it with no further checks: missing keys (`Posting.__required_keys__`, `MISSING_KEY`); required fields `None` (`REQUIRED_FIELDS`, `MISSING_FIELD`); `posted_at` without a timezone (`MISSING_FIELD` — comparing it with an aware "now" would raise, and guessing UTC would be a placeholder); older than 30 days (`STALE`); then `description` HTML → text with BeautifulSoup (`html.parser`, `get_text("\n", strip=True)` — the separator is what puts each bullet on its own line; plain `.text` runs `<li>`s together on compact HTML).
- **`custom_types/posting.py`** — every type, shared or per-ATS (see Types).
- **`helpers/helpers.py`** — date parsing shared by adapters, both returning a timezone-aware `datetime` or `None` when missing or unparseable: `parse_time()` (ISO string; Greenhouse, Ashby) and `parse_epoch()` (epoch milliseconds, read as UTC; Lever).
- **`constants/urls.py`** — one URL builder per ATS, taking the board slug (`greenhouse_jobs(board)` → `…/boards/{board}/jobs?content=true`, `ashby_jobs(board)` → `api.ashbyhq.com/posting-api/job-board/{board}`, `lever_jobs(board)` → `api.lever.co/v0/postings/{board}?mode=json`). `constants/constants.py` holds `REQUIRED_FIELDS`, the required list from Types below, which normalize checks.
- **Reporting** — fetch and normalize each return their results plus a list of `Skip`s; the runner joins them into the end-of-run report. No shared collector object.

What the adapter hands to normalize is already in posting shape, except that `description` is still HTML, or for Lever plain text mixed with HTML list items (ATS-specific escaping already undone; BeautifulSoup handles both) and `posted_at` is a timezone-aware `datetime` (each ATS has its own date format, so parsing it is the adapter's job).

| Step | Takes | Returns |
|---|---|---|
| fetch | board slug | `list[GreenhousePosting]` / `list[AshbyPosting]` / `list[LeverPosting]`, or a `Skip` (`FETCH_FAILED`) |
| reshape | `companies.json` entry + that list | `list[Posting]` |
| normalize | `list[Posting]` | `list[Posting]` (cleaned) + `list[Skip]` |

## Types

All types live in `sourcing/custom_types/posting.py`: the shared `Posting`, `Skip` and `SkipReason`, and one response type per ATS.

**`GreenhousePosting`** — a `TypedDict`: one job exactly as Greenhouse sends it, listing only the keys reshape reads (the response has more). Fetch hands the jobs over untouched; reshape does all the picking, and the whole job object goes into `Posting`'s `raw`. It describes what Greenhouse usually sends, not a guarantee — parsed JSON isn't checked against it, and `company_name`/`first_published` aren't in the docs' list-endpoint example — so reshape reads every key with `.get()`, including the nested `location` (missing, `null` or without a `name` → `None`).

| Field | Type | → `Posting` |
|---|---|---|
| `id` | from Greenhouse's job id | `id` = `greenhouse:{board}:{id}` |
| `company_name` | `str` | `company` |
| `title` | `str` | `title` |
| `location` | `{"name": str}` | `location` = `location.name` |
| `content` | `str`, entity-escaped HTML | `description`, unescaped |
| `absolute_url` | `str` | `url` |
| `first_published` | `str`, ISO 8601 with offset | `posted_at`, via `fromisoformat` |
| `internal_job_id` | `int` | `requisition_key`, as a string |

**`AshbyPosting`**, **`LeverPosting`** — the same idea for Ashby and Lever: each ATS's own key names (camelCase for both), only the keys reshape reads, read with `.get()`. Their mappings are in the Ashby and Lever sections below.

**`Posting`** — a `TypedDict`: a plain dict at runtime, so consumers' `.get()` and `posting_content()` are unchanged. One type for both the adapter's output and normalize's. Every key is always present, one key per row below — no two fields share a key.

| Field | Type | Required | Meaning |
|---|---|---|---|
| `id` | `str \| None` | yes | `{ats}:{board}:{ats_id}`, e.g. `greenhouse:gitlab:8860302002` — namespaced, so ids from different ATSs can't collide in `tracking/` |
| `ats` | `str \| None` | yes | which ATS the posting came from, e.g. `greenhouse` |
| `board` | `str \| None` | yes | the board slug from the company list, e.g. `gitlab` |
| `company` | `str \| None` | yes | the company's display name, e.g. `GitLab` — from the ATS where it sends one (Greenhouse), else from the entry's `company` in `companies.json` (Ashby, Lever). Used in the cover letter's greeting |
| `title` | `str \| None` | yes | the job title as the ATS gives it, e.g. `Senior Backend Engineer (Go)` |
| `location` | `str \| None` | yes | free text as the ATS gives it, e.g. `Remote, Canada; Remote, United Kingdom` — the visa rule reads it |
| `description` | `str \| None` | yes | the posting's body: HTML from the adapter, then plain text after normalize, **each HTML bullet on its own line** |
| `url` | `str \| None` | yes | the posting page |
| `posted_at` | `datetime \| None` | yes | first-published date, timezone-aware. Greenhouse: `first_published`, never `updated_at` — companies bulk-edit old postings, which makes them look fresh. Ashby: `publishedAt`. Lever: `createdAt` (it exposes no separate publish date) |
| `raw` | `dict[str, Any]` | yes | the untouched ATS job object, kept for debugging rules against what the ATS actually sent; never read by the pipeline |
| `employment_type` | `str \| None` | no | full-time / part-time / contract, where the ATS provides it (`None` for Greenhouse) |
| `requisition_key` | `str \| None` | no | the ATS's id for the underlying job when one job is published as several postings (Greenhouse: `internal_job_id`, stored as a string); `tracking/` dedups on company + `requisition_key`. `None` where the ATS has none |
| `workplace_type` | `Literal["remote", "hybrid", "onsite", "unknown"]` | no — never `None` | real values from Lever/Ashby; `unknown` for Greenhouse, where the visa rule falls back to `location` |

Required `None` is what normalize skips (`MISSING_FIELD`).

**`Skip`** — a `TypedDict`, like `Posting`: a note for the end-of-run report about something dropped. Not a kept posting: the posting itself is gone.

| Field | Type | Example |
|---|---|---|
| `what` | `str` — the board slug (fetch) or `"skipping post {id}"` (normalize) | `"acme"`, `"skipping post greenhouse:gitlab:8860302002"` |
| `reason` | `SkipReason` | `SkipReason.STALE` |
| `detail` | `str` — free text, shown in the report | `"http error"`, `"missing fields: company"`, `"post is more than 30 days old"` |

No `step` field: each reason comes from exactly one step, so it would only repeat the reason.

**`SkipReason`** — an Enum: the fixed list of values `Skip.reason` can hold. The runner groups the report by it — exact, unlike matching words in free text (same pattern as `tailoring/write/`'s `WriteError`).

| Value | Produced by | Means |
|---|---|---|
| `FETCH_FAILED` | fetch | request failed or response broken (invalid JSON, no job list) |
| `MISSING_KEY` | normalize | a posting lacks a key — an adapter bug |
| `MISSING_FIELD` | normalize | a required field is `None`, or `posted_at` has no timezone |
| `STALE` | normalize | `posted_at` older than 30 days |

## Normalized posting

Every adapter produces the `Posting` shape — fields, types and meanings are in **Types** above.

**Every posting has every key.** `None` means the ATS didn't provide the value; a missing key is an adapter bug. Normalize checks both:

- **Required** — `id`, `ats`, `board`, `company`, `title`, `location`, `description`, `url`, `posted_at`, `raw`. A posting with any of them `None` is skipped and reported.
- **Optional** — `employment_type` (`None` where the ATS doesn't provide it, e.g. Greenhouse), `requisition_key` (`None` where the ATS has none) and `workplace_type` (`unknown` where the ATS doesn't provide it). An optional field being `None` never skips a posting.

No placeholder values: a value that's missing or failed to parse is `None` (or the posting is skipped), never a stand-in that looks like real data.

**No `requirements` field.** Real ATSs don't deliver a requirements list (Greenhouse and Ashby give one HTML blob; Lever's sections have free-text headings — its adapter merges them all into `description`), and guessing the requirements section by heading would fail silently. Downstream rules scan every line of `description` instead — e.g. `tailoring/gaps/`'s years-of-experience check. A "5 years" in a benefits bullet can then raise the experience gap unnecessarily, which is the safe direction.

**Consumers read named content fields, never the whole dict.** `matching/`'s query, `tailoring/`'s prompts, and the gap rules all go through `posting_content()` (`matching/document_builder/`): `title`, `company`, `location`, `workplace_type`, `employment_type`, `description`. `raw`, ids, urls and dates are stored but never sent into a search, a prompt, or a keyword rule.

## Greenhouse

`boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` — `content=true` is what includes the description. Checked against real responses (coinbase, gitlab).

| Posting field | Greenhouse |
|---|---|
| `id` | `greenhouse:{board}:{id}` |
| `company` | `company_name` |
| `title` | `title` |
| `location` | `location.name` (e.g. "Remote, Canada; Remote, United Kingdom") |
| `description` | `content`, HTML-unescaped by the adapter (it arrives entity-escaped: `&lt;p&gt;`) |
| `url` | `absolute_url` |
| `posted_at` | `first_published` |
| `requisition_key` | `internal_job_id` |
| `employment_type` | `None` — not provided (`metadata` holds company-specific custom fields) |
| `workplace_type` | `unknown` — not provided |
| `raw` | the job object |

**One job, several posts.** Greenhouse can publish one job as several posts — typically one per location — each with its own `id` and the same `internal_job_id` (gitlab: 3 such pairs in 232 posts). Each post stays its own posting and matching ranks them; once one is applied to, `tracking/` treats the rest as duplicates (company + `requisition_key`). Tailoring uses the location of the post actually applied to.

`absolute_url` can point to the company's own careers site rather than a Greenhouse page — not relevant until `form_automation/`.

## Ashby

`api.ashbyhq.com/posting-api/job-board/{board}` — the description is included by default. `?includeCompensation=true` would add pay data; left off, since nothing reads a posting's salary. Checked against real responses (doctolib, getyourguide). Keys are camelCase, and `AshbyPosting` uses them exactly.

| Posting field | Ashby |
|---|---|
| `id` | `ashby:{board}:{id}` (a UUID) |
| `company` | **not in the API** — from the entry's `company` field in `companies.json` |
| `title` | `title` |
| `location` | `location` (primary city only; `secondaryLocations` is left out — 6 of 219 posts had any, all same-country) |
| `description` | `descriptionHtml` — already real HTML, so no unescaping (unlike Greenhouse's `content`) |
| `url` | `jobUrl` |
| `posted_at` | `publishedAt`, via `parse_time()` |
| `requisition_key` | `None` — not provided; Ashby lists extra cities inside one post instead of publishing duplicates |
| `employment_type` | `employmentType` (`FullTime`, `Intern`, `Temporary`, …) |
| `workplace_type` | `workplaceType` mapped: `Remote` → `remote`, `Hybrid` → `hybrid`, `OnSite` → `onsite`; `null` or anything else → `unknown`. `isRemote` is ignored — it's `true` on Hybrid posts |
| `raw` | the job object |

## Lever

`api.lever.co/v0/postings/{board}?mode=json` — without `mode=json` Lever can answer with an HTML page. The response is a bare list of jobs (no wrapper), so fetch checks `isinstance(body, list)`; an empty list is a board with no openings, not a failure. Checked against real responses (spotify, doctrine, malt, contentsquare, blablacar). Lever also runs an EU-hosted API (`api.eu.lever.co`); every current company answers on the global one.

| Posting field | Lever |
|---|---|
| `id` | `lever:{board}:{id}` (a UUID) |
| `company` | **not in the API** — from the entry's `company` field in `companies.json` |
| `title` | `text` |
| `location` | `categories.location` (`categories.allLocations` left out) |
| `description` | `descriptionPlain`, then each of `lists` as its heading (`text`) + its `<li>` items (`content`), joined by newlines; `None` when there's neither. The requirements live in `lists` ("Who You Are", "Requirements"…) — 196 of 210 posts had lists, holding most of the text — so `descriptionPlain` alone would hide them from matching and the gap rules. `additional` (benefits, closing) is left out |
| `url` | `hostedUrl` |
| `posted_at` | `createdAt`, epoch milliseconds, via `parse_epoch()` |
| `requisition_key` | `None` — not provided |
| `employment_type` | `categories.commitment` (e.g. `Full-time`) |
| `workplace_type` | `workplaceType` (already `remote` / `hybrid` / `onsite`), mapped through the same dict-with-`unknown`-default as Ashby, so `null` or an unexpected value → `unknown` |
| `raw` | the job object |

Some companies post in their own language (Doctrine: French); matching compares against English facts, so those score low.

## Filtering and errors

- **Stale filter:** postings older than 30 days (by `posted_at`) are dropped and reported as "skipped (stale)" in the end-of-run report. It's the only filter sourcing applies — role/location/tech fit is decided entirely by `matching/`.
- **Pacing:** `await asyncio.sleep(WAIT_TIME)` (1.5 s, `constants/constants.py`) after each fetched board — all boards of one ATS share one host, so back-to-back requests risk a 429. `asyncio.sleep`, not `time.sleep`, so the shared service isn't blocked.
- **Timeout:** httpx's default (5 s), kept deliberately. On a slow connection some boards then fail as `FETCH_FAILED` (`"http error"`) and come back next run; a run on 2026-11-20's slow network lost 8 of 9 boards this way. Lever is slow to send whole boards even on a normal connection (doctrine: 0.3 s to connect, 40 s in total), so 1–2 Lever boards — a different one each run — usually fail this way.
- **Errors:** a board that fails to fetch (e.g. a 404 after a rename) is skipped and reported ("board fetch failed: acme (http error)" — no adapter's fetch distinguishes a 404 from a timeout: `"http error"`, `"invalid json"` or `"no job list"`); a single posting that can't be normalized (e.g. a required field is `None`) is skipped and reported while the rest of its board proceeds. Nothing is auto-disabled — a repeating failure in the report is the user's cue to fix the entry.

Built for Greenhouse, Ashby and Lever — every v1 ATS. Live on 2026-12-02: Greenhouse 574 postings (9 boards, 1,018 stale), Ashby 85 (2 boards, 125 stale), Lever 70 (7 boards, 156 stale, 2 boards timed out) — 729 across 18 companies, with no missing-key or missing-field skips. Tests deferred. See `../CLAUDE.md` for the decision history.
