# job-application-agent

Repository: <https://github.com/mehmetcagriekici/job-application-agent> (branch [`main`](https://github.com/mehmetcagriekici/job-application-agent/tree/main)).

Job-application automation project — an AI agent that applies to jobs on the user's behalf. Design-first: implementation code is written only where explicitly requested (see [`CLAUDE.md`](CLAUDE.md)).

Runs on a candidate profile in `source_of_truth/` (git-ignored). The repository ships `source_of_truth.example/`, a fictional candidate in the same format, so everything can be read, tested and run without real personal data — see its README.

## Modules

| Folder | Status | Purpose |
|---|---|---|
| [`source_of_truth/`](source_of_truth.example/README.md) | Built, in use | Profile store the rest of the pipeline reads from. Git-ignored; the link shows the fictional example in the same format |
| [`sourcing/`](sourcing/README.md) | Built (Greenhouse, Ashby, Lever) | Pulls job listings from ATS career pages |
| [`matching/`](matching/README.md) | Built, in use | Fit-scoring against the profile store |
| [`tailoring/`](tailoring/README.md) | Built, in use | Generates per-job resume/cover letter and screening-question answers |
| [`form_automation/`](form_automation/README.md) | Planned | Per-ATS form-filling and submission |
| [`tracking/`](tracking/README.md) | Built | Records of applied/excluded postings; dedup after sourcing |
| [`review_gate/`](review_gate/README.md) | Built for the cover letter | Checks generated materials for honesty/relevance before submission |
| [`runner/`](runner/README.md) | In progress | The run loop: source → dedup → match → rank → generate (no submission yet) |

`tailoring/` splits further into `llm/`, `prompts/`, `write/`, and `gaps/` submodules.

## Pipeline

`Data -> Hybrid Search -> Application Generator -> Application Controller -> Application API`

- **Hybrid Search** (`matching/`) — deterministic fit-scoring, no LLM.
- **Application Generator** (`tailoring/`) — takes matched postings in rank order (most facts above the matching threshold first) until the run's cap is reached; generates the resume, cover letter, and free-text answers.
- **Application Controller** (`review_gate/`) — a code check (no invented names) and then a second LLM check the Generator's output for honesty (traceable to `source_of_truth/`) and relevance (addresses the posting); a sentence that fails is dropped from the letter; too little left, or an irrelevant application means it isn't sent and the posting gets a permanent exclusion record.
- **Application API** (`form_automation/`, TypeScript; how Python hands it applications — likely a thin Go bridge — is designed together with it) — submits what the Controller let through. Nobody approves anything by hand (2026-12-23).

A duplicate check against `tracking/` runs right after sourcing, before matching, so a posting already applied to — or permanently excluded, because its generation failed or its letter couldn't be sent — never burns a match/generate cycle.

## Deployment model

v1 runs as **one Docker container** on the user's own machine, for hours at a time (decided 2026-12-16 — supersedes the earlier local-k8s design). Inside it, one runner process covers every v1 ATS (Greenhouse, Ashby, Lever), ranking their postings together; LinkedIn/Glassdoor are out of scope. Ollama runs on the host, not in the container. `source_of_truth/`, `tracking/records/` and `runner/output/` are mounted in: the profile read-only, the other two read-write. Several parallel instances are out for v1 — one CPU model serializes generation anyway, and `tracking/` assumes a single writing process. The user starts runs by hand and reads the end-of-run report afterward — this isn't a hands-off system.

**Not built yet:** the Dockerfile — today `python -m runner` runs from a local `.venv` (see `runner/README.md`).

## Run lifecycle

**Goal:** not every possible job, but the best-matching ones — 10–50 applications a week.

1. **Start.** `python -m runner` with a run duration and an application cap. Python owns the whole loop; once `form_automation/` exists, each application that passes the checks is handed to it and its result comes back, so the runner can count submissions.
2. **Fetch once.** Every enabled company board, fetched once — no re-fetching mid-run; at ~20 minutes of generation per application, discovery isn't the bottleneck (`sourcing/`).
3. **Filter.** Drop postings older than 30 days, and postings `tracking/` already holds — applied to, or permanently excluded.
4. **Match and rank.** `matching/` decides pass/fail; passing postings are ranked by `matching_fact_count`, ties broken by newest `posted_at` first, then by id.
5. **Generate, top down.** `tailoring/` generates for the highest-ranked posting, `review_gate/` drops the letter's false sentences, and what's left is submitted if it's enough and answers the posting, and not sent otherwise. Repeat until the **submitted-application cap** or the run-duration is reached.
6. **What happens to each posting:**
   - **Submitted** → a full application record in `tracking/` (with the generated text).
   - **Content failure** (bad model output for this posting, a prompt or output too long, no matched project), **too little left of the letter after the Controller's checks, or a letter that doesn't answer the posting**, or **a cover letter over one page** → not sent, a permanent exclusion record in `tracking/` with the reason, and a log line saying why. It comes back only if the user deletes its record (e.g. after a fix they expect to solve it).
   - **Infrastructure failure** (Ollama down or timing out, Chromium crashing) → no record, and **the run stops**; the posting comes back next run. See `tailoring/write/README.md` for which error is which.
   - **Matched but not reached** → no record; re-ranked next run.

   Just before submitting, `tracking/` is checked again for the same company + role — the check at the start may be hours old by then. It would mostly catch records added by hand during the run (`tracking/README.md`).
7. **End-of-run report**, for the user to read at their own pace: submitted, matched-but-not-submitted, skipped and errors — specifically stale postings, boards that failed to fetch (with the error), postings that couldn't be normalized, and exclusions written (with reason).

**No notifications (decided 2026-12-23):** the app runs in the background and never asks the user anything. The run's log is the review: the user reads it after closing a run of several hours. A sentence the checks flag is dropped from the letter and logged; an application that can't be sent gets an exclusion record and a log line saying why. Details in `review_gate/README.md`.

## Python service setup

From the repository root (the single import root — every module imports as `matching.x` / `tailoring.x`):

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt           # pinned; declares PyTorch's CPU-only index itself
pip install -e . --no-deps                # makes every module (sourcing/, matching/, ...) importable
playwright install --with-deps chromium   # tailoring/write renders PDFs via headless Chromium
python -m nltk.downloader punkt_tab stopwords  # matching's tokenizer data (else downloaded on first import -- fails offline)
sudo apt install fonts-liberation         # the templates pin Liberation Sans (see below)
ollama pull qwen3:30b-a3b-instruct-2507-q4_K_M   # tailoring/llm's default model (~18 GB)
```

**Ollama server setting:** serve one request at a time — `OLLAMA_NUM_PARALLEL=1` in the Ollama service's environment (e.g. `sudo systemctl edit ollama` → `[Service]` / `Environment="OLLAMA_NUM_PARALLEL=1"`, then restart). `tailoring/llm`'s token cap and timeout reasoning assume a single slot, and each extra slot would need its own 16k-token context in RAM. Observed as the effective behavior on this machine already; this pins it.

The same steps belong in the container image once one exists. `fonts-liberation` matters beyond looks: the one-page check counts the rendered PDF's pages, so a machine falling back to a different font could flip identical content between one and two pages.

Lint/format with `uvx ruff check .` and `uvx ruff format .` (config in `pyproject.toml`; not a project dependency).

## Tech stack

| Service | Language | Owns |
|---|---|---|
| Bridge (deferred) | Go | Only if `form_automation/` needs one: hands Python's finished applications to the TypeScript form service. Thin — no pipeline sequencing or tracking writes. Not part of v1 until then. |
| Content/logic service | Python | `sourcing/`, `matching/`, `tailoring/`, `tracking/`, `review_gate/` — internal modules calling each other directly. Hosts local LLM inference via Ollama, CPU-only — default model `qwen3:30b-a3b-instruct-2507-q4_K_M` (since 2026-12-22; `qwen2.5:14b` before), slow (~20 minutes per application, checks included, measured 2026-12-31) by accepted design. |
| Form service | TypeScript | `form_automation/` — browser automation for JS-heavy application forms. |

The LLM is constrained to organizing/formatting content and answering form fields strictly from `source_of_truth/` — never inventing facts, same honesty principle as `CLAUDE.md`.

**Prompt injection defense:** job posting text is attacker-controlled and reaches two LLM calls — the Generator and the Controller's relevance check. Both wrap it like a system-prompt boundary, explicitly labeled as untrusted data rather than instructions — structural, not a separate detection step. `matching/`'s search is deterministic and needs no such defense.

**Screening questions:** deterministic ones (work authorization, visa, salary, notice period, language, EEO) are structured fields in `source_of_truth/`, answered without the LLM. The LLM only handles generative work — resume tailoring, cover letters, free-text/behavioral answers — always drawn from `source_of_truth/`, never invented. No answer caching — every answer regenerates fresh.
