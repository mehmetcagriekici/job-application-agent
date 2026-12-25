import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import Error as PlaywrightError
from pypdf.errors import PyPdfError

from matching.matcher.matcher import is_fit_fact
from review_gate.llm_check import (
    HONESTY_SYSTEM_PROMPT,
    RELEVANCE_JSON_SCHEMA,
    RELEVANCE_SYSTEM_PROMPT,
    build_honesty_prompt,
    build_relevance_prompt,
    honesty_schema,
    read_honesty,
    read_relevance,
)
from review_gate.name_check import FlaggedName, split_sentences
from sourcing.custom_types.posting import Posting
from tailoring.gaps.gaps import GapDecision, decide_gaps
from tailoring.gaps.stack_sentence import stack_sentence
from tailoring.llm.client import (
    OllamaError,
    OutputTooLongError,
    PromptTooLongError,
    llm_ollama,
    prompt_fits,
)
from tailoring.prompts.application import build_application_prompt
from tailoring.prompts.cover_letter import build_cover_letter_prompt
from tailoring.prompts.resume import build_resume_prompt
from tailoring.prompts.system_prompt import SYSTEM_PROMPT
from tailoring.write.write import (
    COVER_LETTER_JSON_SCHEMA,
    CoverLetter,
    ParseResult,
    Resume,
    WriteError,
    WriteResult,
    application_answers_schema,
    parse_application_answers,
    resume_choice_schema,
    write_cover_letter,
    write_resume,
)

logger = logging.getLogger(__name__)


@dataclass
class GenerateResult:
    # None means that step was never reached (aborted earlier, or the LLM
    # call itself failed) -- a WriteResult/ParseResult with .error set means
    # it was reached and failed. See write/README.md's WriteError note.
    resume: WriteResult | None = None
    cover_letter: WriteResult | None = None
    application: ParseResult | None = None
    # every known gap's applies/doesn't-apply decision and why (gaps/gaps.py),
    # for the log and review_gate/ -- set before any LLM call
    gap_decisions: list[GapDecision] = field(default_factory=list)


# A broken LLM response has no content to show anyone, and there are no
# retries (see write/README.md) -- so the application is dead, and spending
# the single Ollama slot on its remaining calls would only delay every other
# posting queued behind it. OVERFLOW is deliberately not here: that content is
# real, so generation continues -- the application just isn't sent. (For
# what each failure means for the posting afterwards -- excluded or retried
# next run -- see write.py's CONTENT_FAILURES / INFRASTRUCTURE_FAILURES.)
# UNSUPPORTED_NAME is dead the same way: the letter named something the model
# wasn't given, so it was never rendered.
_BROKEN_RESPONSE = (
    WriteError.INVALID_JSON,
    WriteError.VALIDATION_ERROR,
    WriteError.UNSUPPORTED_NAME,
)


# Facts kept out of the resume and cover letter prompts: exactly the ones
# matching doesn't count as fit (matching.matcher.is_fit_fact) -- known_gap:*
# (the cover letter gets the gaps that apply in their own block), education
# (GPA, degree status), professional_experience, job_preference:* (screening
# answers like visa and salary), and the logistics preferences (work_mode,
# regions...: "remote preferred" doesn't belong in a letter for an on-site
# role). Otherwise a fact search happened to return could put a gap the
# posting never asked about straight back into the letter. One definition,
# shared with matching, instead of a second list here that drifted from it.
# The application call keeps all facts -- a free-text answer about experience
# or education must stay honest.
def _writing_facts(facts: list[dict]) -> list[dict]:
    return [f for f in facts if is_fit_fact(f["doc_id"])]


# The cover letter's facts (2026-12-25): only the projects the resume shows, so the
# two match and one project can't get credit for another's work -- and without
# `turning_points`, the long stories, which made up about half of the text. The
# form answers keep those: behavioral questions need them.
def _letter_facts(facts: list[dict], projects: list[str]) -> list[dict]:
    kept = []
    for f in facts:
        if f["doc_id"].startswith("project:"):
            if f["doc_id"].removeprefix("project:") not in projects:
                continue
            project = json.loads(f["content"])
            project.pop("turning_points", None)
            f = {**f, "content": json.dumps(project, ensure_ascii=False)}
        kept.append(f)
    return kept


# Job posting IDs come from outside (ATS data), so they're encoded into a safe
# filename stem before touching the filesystem -- an ID containing "/" or ".."
# must not be able to escape output_dir. Letters, digits, "_" and "-" stay;
# every other character becomes "~" plus its UTF-8 bytes in hex (":" -> "~3a").
# "~" itself is always encoded, so the mapping is reversible: two different
# IDs can never share a stem. (Replacing with "_" made "greenhouse:acme_co:1"
# and "greenhouse:acme:co_1" collide -- in tracking/, which keys its files by
# this stem, that would be a silent false "already applied".) tracking/ (not
# yet built) should reuse this function.
_FILENAME_SAFE = re.compile(r"[A-Za-z0-9_-]")


def filename_stem(posting_id: object) -> str:
    text = str(posting_id)
    if not re.search(r"[A-Za-z0-9]", text):
        raise ValueError(f"job posting id {posting_id!r} has no letters or digits")
    return "".join(
        char if _FILENAME_SAFE.fullmatch(char) else "".join(f"~{b:02x}" for b in char.encode())
        for char in text
    )


# Drops the lowest-ranked facts (facts arrive best first, as matching ranks
# them) until the prompt fits the context budget. Without this, a posting that
# matches most of the candidate's projects -- a top-ranked one -- produced a
# prompt over budget, failed as PROMPT_TOO_LONG, and was excluded for good: the
# project facts alone are ~43k characters. PROMPT_TOO_LONG can still happen,
# but only when the posting itself doesn't fit even with no facts -- a property
# of that posting.
def fit_facts(build_prompt: Callable[[list[dict]], str], facts: list[dict]) -> list[dict]:
    kept = list(facts)
    while kept and not prompt_fits(SYSTEM_PROMPT, build_prompt(kept)):
        kept.pop()
    # Not even the best-ranked fact fits: return them all, so llm_ollama()'s
    # length check fails the call as PROMPT_TOO_LONG -- rather than sending a
    # prompt with no facts, which the model fills from the posting alone.
    if facts and not kept:
        return facts
    if len(kept) < len(facts):
        dropped = [f["doc_id"] for f in facts[len(kept) :]]
        logger.warning("generate: dropped lowest-ranked facts to fit the prompt: %s", dropped)
    return kept


# One LLM call, with every failure llm_ollama() can raise mapped to its
# WriteError -- explicitly, by type. Returns (response, None) or (None, error).
async def _call_llm(
    step: str,
    prompt: str,
    schema: dict,
    system_prompt: str = SYSTEM_PROMPT,
    temperature: float = 0.2,
) -> tuple[str | None, WriteError | None]:
    try:
        return await llm_ollama(prompt, system_prompt, schema, temperature=temperature), None
    except PromptTooLongError:
        logger.exception("generate: %s prompt too long", step)
        return None, WriteError.PROMPT_TOO_LONG
    except OutputTooLongError:
        logger.exception("generate: %s output hit the token cap", step)
        return None, WriteError.OUTPUT_TOO_LONG
    except OllamaError:
        logger.exception("generate: %s LLM call failed", step)
        return None, WriteError.LLM_FAILURE


# When a later step kills the application (a content or infrastructure
# failure), PDFs already rendered for it are useless -- the application has
# concluded -- so they're deleted here rather than left for a caller that may
# never come. Their parsed text stays in .content.
def _discard_rendered(result: GenerateResult) -> GenerateResult:
    for written in (result.resume, result.cover_letter):
        if written is not None and written.path is not None:
            Path(written.path).unlink(missing_ok=True)
            written.path = None
    return result


# The LLM check on the letter's model-written text (review_gate/llm_check.py):
# None if it passed, else why it failed and what was flagged. Honesty first, one
# call per sentence, stopping at the first false one: the letter won't be sent,
# and each call takes minutes. Then relevance. Temperature 0, since a check should
# give the same answer twice. An answer that can't be read fails the check:
# "couldn't tell" must not mean "send it".
async def _review_letter(
    experience: str, projects: list[str], facts: list[dict], job_posting: Posting
) -> tuple[WriteError, list[FlaggedName]] | None:
    sentences = split_sentences(experience)
    for i, sentence in enumerate(sentences):
        response, error = await _call_llm(
            f"honesty check {i + 1}/{len(sentences)}",
            build_honesty_prompt(sentence, " ".join(sentences[:i]), facts),
            honesty_schema(facts),
            HONESTY_SYSTEM_PROMPT,
            temperature=0,
        )
        if error or response is None:
            return error or WriteError.LLM_FAILURE, []
        try:
            flagged = read_honesty(response, sentence, facts)
        except ValueError as e:
            logger.warning("generate: honesty check answer unreadable: %s", e)
            return WriteError.VALIDATION_ERROR, []
        if flagged:
            return WriteError.UNSUPPORTED_CLAIM, flagged

    response, error = await _call_llm(
        "relevance check",
        build_relevance_prompt(job_posting, projects, experience),
        RELEVANCE_JSON_SCHEMA,
        RELEVANCE_SYSTEM_PROMPT,
        temperature=0,
    )
    if error or response is None:
        return error or WriteError.LLM_FAILURE, []
    try:
        reason = read_relevance(response)
    except ValueError as e:
        logger.warning("generate: relevance check answer unreadable: %s", e)
        return WriteError.VALIDATION_ERROR, []
    if reason is not None:
        return WriteError.IRRELEVANT, [FlaggedName(name="not relevant", sentence=reason)]
    return None


async def generate(
    facts: list[dict],
    job_posting: Posting,
    profile: dict,
    questions: list[dict],
    known_gaps: list[dict],
    output_dir: str,
) -> GenerateResult:
    # No implicit None-checks: llm_ollama raises OllamaError instead of
    # returning None on failure (see llm/client.py), and write_resume/
    # write_cover_letter raise playwright.async_api.Error/pypdf.errors.PyPdfError
    # for the failure modes they don't fully resolve into a WriteResult
    # themselves (bad JSON/failed validation/overflow do; a Chromium crash or an
    # unreadable output PDF don't). Both are caught here, explicitly, and turned
    # into the matching WriteError. Anything else is a genuine bug and is left
    # to propagate rather than being caught and hidden.
    result = GenerateResult()
    # profile.json: its `personal` block fills both documents' headers, its
    # `summary` (the candidate's own words) anchors the resume summary
    personal = profile["personal"]

    # known_gaps is known-gaps.json's full list, independent of hybrid_search's
    # ranking (option (b), ../CLAUDE.md). Empty means the caller didn't load it
    # -- every gap would silently count as "doesn't apply".
    if not known_gaps:
        raise ValueError("generate: known_gaps is empty -- load known-gaps.json")
    # Which gaps the cover letter raises is decided here, in code, before any
    # LLM call: only the ones the posting actually asks about.
    result.gap_decisions = decide_gaps(job_posting, known_gaps)
    gaps_to_raise = [d for d in result.gap_decisions if d.applies]
    writing_facts = _writing_facts(facts)

    # Per-application filenames, keyed by job posting ID (the same convention
    # tracking/ is designed to use for its per-application JSON files -- see
    # ../tracking/README.md; not built yet). Without this, every call to generate()
    # would write to the same "resume.pdf"/"cover_letter.pdf", silently
    # overwriting whatever the previous posting produced. A missing "id" is a
    # malformed job_posting -- let the KeyError propagate rather than papering
    # over it with a fallback name. output_dir is required so files never land
    # in whatever directory the process happens to run from.
    stem = filename_stem(job_posting["id"])
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    resume_path = str(out / f"{stem}_resume.pdf")
    cover_letter_path = str(out / f"{stem}_cover_letter.pdf")
    # Run once: the same trimmed list feeds the prompt and the names the model
    # may choose from, so it can't pick a project it was never shown. Not named
    # `facts` -- that parameter holds every fact, which the application call
    # below still needs.
    resume_facts = fit_facts(
        lambda fs: build_resume_prompt(fs, job_posting),
        writing_facts,
    )
    # the projects and certifications the resume may show: the ones still in the
    # prompt after matching and trimming (matching's ids are "project:<name>" and
    # "certification:<name>"). No certification is fine -- the schema then leaves
    # the field out.
    project_names = [
        f["doc_id"].removeprefix("project:")
        for f in resume_facts
        if f["doc_id"].startswith("project:")
    ]
    certification_names = [
        f["doc_id"].removeprefix("certification:")
        for f in resume_facts
        if f["doc_id"].startswith("certification:")
    ]
    # nothing to choose from -- fail before the ~40 min resume call that
    # couldn't succeed; returning here skips the cover letter too
    if not project_names:
        logger.warning("generate: no project among the facts kept for the resume")
        result.resume = WriteResult(path=None, error=WriteError.NO_PROJECTS)
        return result

    # generate resume: the model only chooses which projects and certifications;
    # write_resume() fills everything else in from profile.json, summary included
    response, error = await _call_llm(
        "resume",
        build_resume_prompt(resume_facts, job_posting),
        resume_choice_schema(project_names, certification_names),
    )
    if error:
        result.resume = WriteResult(path=None, error=error)
        return result
    if response is None:
        return result
    try:
        result.resume = await write_resume(response, profile, resume_path)
    except (PlaywrightError, PyPdfError):
        logger.exception("generate: rendering the resume failed")
        # a crashed render may have left a partial file behind
        Path(resume_path).unlink(missing_ok=True)
        result.resume = WriteResult(path=None, error=WriteError.RENDER_FAILURE)
        return result
    if result.resume.error in _BROKEN_RESPONSE:
        return result

    resume = result.resume.content
    shown = [p.name for p in resume.projects] if isinstance(resume, Resume) else []

    # generate cover letter -- the facts that fit are kept, so the name check in
    # write_cover_letter() compares the draft with exactly what the model saw
    letter_facts = fit_facts(
        lambda fs: build_cover_letter_prompt(fs, job_posting),
        _letter_facts(writing_facts, shown),
    )
    response, error = await _call_llm(
        "cover letter",
        build_cover_letter_prompt(letter_facts, job_posting),
        COVER_LETTER_JSON_SCHEMA,
    )
    if error:
        result.cover_letter = WriteResult(path=None, error=error)
        return _discard_rendered(result)
    if response is None:
        return result
    # each applicable gap's own text, word for word, and right after the one that
    # quoted a years requirement, which projects used the stack it names
    gap_texts = []
    for d in gaps_to_raise:
        gap_texts.append(d.text)
        sentence = stack_sentence(d.requirements, profile["projects"])
        if sentence is not None:
            gap_texts.append(sentence)
    try:
        result.cover_letter = await write_cover_letter(
            response,
            personal,
            output_path=cover_letter_path,
            gap_texts=gap_texts,
            facts=letter_facts,
            role=job_posting.get("title"),
            company=job_posting.get("company"),
        )
    except (PlaywrightError, PyPdfError):
        logger.exception("generate: rendering the cover letter failed")
        Path(cover_letter_path).unlink(missing_ok=True)
        result.cover_letter = WriteResult(path=None, error=WriteError.RENDER_FAILURE)
        return _discard_rendered(result)
    if result.cover_letter.error in _BROKEN_RESPONSE:
        return _discard_rendered(result)

    # check what the model wrote -- not for a letter over one page, which isn't
    # sent anyway
    letter = result.cover_letter.content
    if result.cover_letter.error is None and isinstance(letter, CoverLetter):
        failed = await _review_letter(letter.experience, shown, letter_facts, job_posting)
        if failed is not None:
            result.cover_letter.error, result.cover_letter.flagged = failed
            for f in result.cover_letter.flagged:
                logger.warning("generate: LLM check: %r: %s", f["name"], f["sentence"])
            return _discard_rendered(result)

    # generate form answers -- skipped when the form has no free-text
    # questions, rather than spending a full LLM call on an empty object
    if not questions:
        result.application = ParseResult(answers={})
        return result
    response, error = await _call_llm(
        "application",
        build_application_prompt(
            fit_facts(lambda fs: build_application_prompt(fs, job_posting, questions), facts),
            job_posting,
            questions,
        ),
        application_answers_schema(questions),
    )
    if error:
        result.application = ParseResult(answers=None, error=error)
        return _discard_rendered(result)
    if response is None:
        return result
    # parse_application_answers is sync -- no rendering, so no Playwright/pypdf
    # failure mode to catch here the way write_resume/write_cover_letter have.
    result.application = parse_application_answers(response, questions)
    if result.application.error in _BROKEN_RESPONSE:
        return _discard_rendered(result)

    return result
