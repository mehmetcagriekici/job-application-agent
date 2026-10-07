# matching

Fit-scoring: job posting vs. `source_of_truth` — fully deterministic, no LLM in the pass/fail decision.

**Language: Python** — internal module of the shared Python service (see `../README.md`).

## How it works

One call, `hybrid_search(job_posting, source_of_truth)`, per posting. No chained stages, no per-instance `job_config` filter — `job_config` is reduced to ATS selection only (a sourcing/routing concern), and role/location/tech preferences live in the shared `source_of_truth/preferences.json` instead.

`hybrid_search` combines embedding search (sentence-transformers, CPU-only, cosine similarity) with keyword search (BM25) via RRF fusion — no structured field-diff.

**Corpus/query direction:** `source_of_truth` is the indexed corpus, one `Document` per atomic fact (every skill, project, known-gap, story, and preference item gets its own `Document(id, content)`, built via `json.dumps` of that fact). `job_posting` is the query string (same `json.dumps` treatment). So results come back as *your own facts*, ranked by relevance to a given posting — not the posting's requirements ranked against your profile.

**Pass/fail signal:** `rrf_search`'s fused `rrf_score`, as returned. Known imprecision, accepted: it's rank-based (`1 / (rank + 60)`), not similarity-magnitude, so a corpus's top-ranked fact scores in roughly the same range whether it's a strong match or just the least-bad option available.

**Threshold:** a posting passes when at least 4 distinct **fit** facts score `rrf_score` ≥ 0.028 against it — gap and screening-answer facts (`known_gap:*`, `job_preference:*`, `professional_experience`, see `NON_FIT_FACT_PREFIXES`) don't count, since they match nearly every posting; they stay in the results and reach the generator. Recalibrated 2026-10-07 after that exclusion, ranking every fact (no result cap — a cap would start dropping facts once the corpus passed it, shifting every score), deterministic tie-breaking by doc id, and indexing `profile.summary`: the mismatch fixture now has 0 fit facts at every threshold from 0.027 to 0.032, and 0.028 leaves the relevant fixtures at 7/6/7 against the minimum of 4. Still four synthetic fixtures — re-run `scripts/calibrate_threshold.py` after any `source_of_truth` change, and recalibrate against real ATS data once sourcing exists.

**Known blind spot:** `rrf_score` has no concept of polarity. On one test posting, `known_gap:visa_sponsorship_needed` scored as a *matching* fact against a posting that explicitly offers no sponsorship — the two texts share vocabulary even though the posting is a disqualifying mismatch. Matching was always designed to be blind to deal-breakers like this (see Soft/inferred requirements below); worth flagging for `review_gate/`, since a "passed" match says nothing about whether the matched facts are actually favorable.

**Soft/inferred requirements** (e.g. "strong communication skills") are dropped rather than arbitrated — not resolved by an LLM or anything else. Accepted tradeoff, revisit only if it costs real matches.

Sourcing applies no pre-filter — role/location/tech fit is decided entirely here. Postings that pass are **ranked by `matching_fact_count`** (the number of fit facts at or above the threshold, returned by `evaluate_posting`; ties ranked deterministically) and handed to `tailoring/` highest first, until the run's submitted-application cap is reached (decided 2026-10-07 — the goal is the best-matching 10–50 applications a week, not every match). The LLM has no vote on fit, only on generating materials for postings matching has already approved.

## Document construction

`document_builder/document_builder.py`'s `build_source_of_truth_documents()` loads the five `source_of_truth` files and produces one `Document` per atomic fact (skills, projects — merged across `profile.json` and `projects-detail.json` by name — certifications, education, professional-experience note, each `job_preferences` field, each known-gap, each story, each preference item). `job_posting_to_query()` is `json.dumps()` on the posting dict. Both use `ensure_ascii=False`, so non-ASCII text ("München", "İstanbul") stays intact instead of becoming `\u` escapes that split words. A project in `profile.json` with no matching `projects-detail.json` entry (by exact name) is still indexed, without the incident-level detail, and logs a warning.

`profile["summary"]` is indexed as one fact (`summary`) — the candidate's own fit statement. Excluded from the corpus: `profile["personal"]` (not a fit signal), `profile["eeo"]` (kept out so protected-characteristic text never influences a match score), and the empty `screening_answers`/`work_experience` fields.

## Types

`job_posting` and `source_of_truth` entries both reduce to `Document(id, content)` — a stable id plus flattened text — so `hybrid_search` treats both uniformly. It returns `id` plus the matched `Document` itself, not a bare id.

`tailoring/`'s Generator consumes `evaluate_posting`'s `matching_facts` (every fact at or above the threshold) as `(id, content)` pairs directly, as returned — no resolve-by-id step back to a richer structured record. This works because each `Document`'s `content` is already the full serialized atomic fact; there's no structure left to resolve. See `../tailoring/README.md`'s Generator input note.

## Implementation

Adapted from an older RAG project, stripped of parts specific to that project (S3/Redis storage, msgpack conversion, multi-tenant plumbing) — this module has no caching layer and no user concept.

- `inverted_index/` — BM25 keyword search over `Document`s, built fresh per query.
- `semantic_index/` — sentence-transformers (`all-MiniLM-L6-v2`) embeddings, cosine similarity. Both facts and the posting are split into 128-token windows (32 overlap) measured in the model's own tokens — the model silently truncates past 256 tokens (a project fact runs up to ~1500, a posting ~350, and a posting's requirements come last), and it was trained on 128-token sequences. A fact's score is its best (posting chunk, fact chunk) pair. The model itself is loaded once per process and reused; embeddings are still recomputed on every call.
- `helpers/` — shared stateless pieces: `calc_rrf_score`, tokenization (English stopwords and JSON punctuation dropped — every `json.dumps`'d fact and posting shares `{ } : ,` and quote tokens, which only added BM25 noise), token-window chunking.
- `hybrid_search/` — fuses the BM25 and semantic ranked lists via `calc_rrf_score` (`HybridSearch.rrf_search`). A corpus+query search primitive, not a pass/fail gate by itself.
- `document_builder/` — turns the `source_of_truth` files (plus a posting) into `Document`s / a query string.
- `matcher/` — `evaluate_posting()` ties `document_builder` and `hybrid_search` together and applies the threshold rule (`is_match`) to produce the pass/fail verdict.

## Reproducibility

`../requirements.txt` (pinned freeze) and `../pyproject.toml` (direct deps, grouped by module — matching's are `numpy`, `nltk`, `sentence-transformers`, `pydantic`) live at `agent/`, shared across the whole Python service. The venv lives at `../venv`, gitignored. `torch` installs as a `+cpu` build from PyTorch's own index, which `requirements.txt` declares itself (`--extra-index-url`).

## Calibration fixtures

`fixtures/postings/` holds synthetic job postings used to stress-test the threshold — run via `python scripts/calibrate_threshold.py`, which prints each posting's pass/fail and matching-fact breakdown, checks it against the script's `EXPECTED` verdicts (relevant postings must pass, `sales_manager_mismatch.json` must fail), and exits non-zero if any fixture gets the wrong verdict. Not a pytest suite — a manual calibration script.

Status: design and code complete, pending recalibration against real ATS data. See `../CLAUDE.md`.
