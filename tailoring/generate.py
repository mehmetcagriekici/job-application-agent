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
    projects_backed,
    projects_named,
    read_honesty,
    read_relevance,
)
from review_gate.name_check import (
    FlaggedName,
    check_cover_letter,
    find_strengthening,
    split_sentences,
)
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
    render_cover_letter,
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


# Results of writing a document after which the application can't be sent: a
# broken LLM response, or a document over one page. There are no retries (see
# write/README.md), so spending the single Ollama slot on its remaining calls
# would only delay every other posting queued behind it. (For what each failure
# means for the posting afterwards -- excluded or retried next run -- see
# write.py's CONTENT_FAILURES / INFRASTRUCTURE_FAILURES.)
_NOT_SENT = (WriteError.INVALID_JSON, WriteError.VALIDATION_ERROR, WriteError.OVERFLOW)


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
# this stem, that would be a silent false "already applied".)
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


# What must be left of a letter after the checks have dropped its false
# sentences (decided 2026-12-25); less isn't worth sending. Two projects, or one
# if the resume shows only one.
_MIN_SENTENCES = 3
_MIN_PROJECTS = 2


# What the checks made of a letter: the text that may be sent, what was
# flagged on the way, and an error if it can't be sent at all.
@dataclass
class _Review:
    experience: str
    flagged: list[FlaggedName]
    error: WriteError | None = None


# The review_gate checks on the letter's model-written text, sentence by sentence:
# first the name check and the strengthening words, in code, then one LLM call for
# false claims. A sentence that fails any is dropped and the rest is kept, so one
# bad sentence doesn't cost the job. Then relevance, on what's left. Temperature 0,
# since a check should give the same answer twice.
async def _review_letter(
    experience: str,
    projects: list[str],
    facts: list[dict],
    job_posting: Posting,
    location: str | None,
) -> _Review:
    paragraphs = [split_sentences(p) for p in re.split(r"\n\s*\n", experience)]
    unchecked = sum(len(p) for p in paragraphs)
    kept: list[list[str]] = []
    covered: set[str] = set()
    # the project "it" or "the system" means to a reader: the last one named
    last_named: set[str] = set()
    flagged: list[FlaggedName] = []
    # which check to name if too little is left
    too_little = WriteError.UNSUPPORTED_NAME

    def text() -> str:
        return "\n\n".join(" ".join(p) for p in kept if p)

    for paragraph in paragraphs:
        kept.append([])
        for sentence in paragraph:
            # Too little can be left whatever the rest says: stop, each call
            # takes the better part of a minute.
            if sum(len(p) for p in kept) + unchecked < _MIN_SENTENCES:
                return _Review(text(), flagged, too_little)
            unchecked -= 1
            invented = check_cover_letter(sentence, facts, job_posting.get("company"), location)
            if invented:
                flagged += [
                    FlaggedName(name=f"{f['name']} (not in the facts)", sentence=sentence)
                    for f in invented
                ]
                continue
            # the facts of the project it's about, and those tied to no project; not
            # the preferences, which say what the candidate wants
            about = projects_named(sentence, facts) or last_named
            own = [
                f for f in facts
                if f["doc_id"] in about or not f["doc_id"].startswith(("project:", "preference:"))
            ]  # fmt: skip
            stronger = find_strengthening(sentence, own if about else facts)
            if stronger:
                flagged += [
                    FlaggedName(name=f"{word} (stronger than the facts)", sentence=sentence)
                    for word in stronger
                ]
                too_little = WriteError.UNSUPPORTED_CLAIM
                continue
            # checked against the kept text, not the whole draft
            response, error = await _call_llm(
                "honesty check",
                build_honesty_prompt(sentence, text(), facts),
                honesty_schema(facts),
                HONESTY_SYSTEM_PROMPT,
                temperature=0,
            )
            if error or response is None:
                return _Review(text(), flagged, error or WriteError.LLM_FAILURE)
            try:
                wrong = read_honesty(response, sentence, facts)
            except ValueError as e:
                # couldn't tell, so it's dropped like a false one
                logger.warning("generate: honesty check answer unreadable: %s", e)
                wrong = [FlaggedName(name="check answer unreadable", sentence=sentence)]
            if wrong:
                flagged += wrong
                too_little = WriteError.UNSUPPORTED_CLAIM
                continue
            # True of its own project, but would a reader know which one? If the
            # sentence that introduced it was dropped, "The system uses Go" says it
            # of the project before (2026-12-31: a hackathon agent got another
            # project's whole architecture that way).
            backed = projects_backed(response, facts)
            if backed and not backed & about:
                flagged.append(
                    FlaggedName(name="its project isn't the last one named", sentence=sentence)
                )
                too_little = WriteError.UNSUPPORTED_CLAIM
                continue
            last_named = about
            kept[-1].append(sentence)
            covered |= backed

    enough = sum(len(p) for p in kept) >= _MIN_SENTENCES
    if not enough or len(covered) < min(_MIN_PROJECTS, len(projects)):
        return _Review(text(), flagged, too_little if flagged else WriteError.UNSUPPORTED_CLAIM)

    response, error = await _call_llm(
        "relevance check",
        build_relevance_prompt(job_posting, projects, text()),
        RELEVANCE_JSON_SCHEMA,
        RELEVANCE_SYSTEM_PROMPT,
        temperature=0,
    )
    if error or response is None:
        return _Review(text(), flagged, error or WriteError.LLM_FAILURE)
    try:
        reason = read_relevance(response)
    except ValueError as e:
        logger.warning("generate: relevance check answer unreadable: %s", e)
        return _Review(text(), flagged, WriteError.VALIDATION_ERROR)
    if reason is not None:
        flagged.append(FlaggedName(name="not relevant", sentence=reason))
        return _Review(text(), flagged, WriteError.IRRELEVANT)
    return _Review(text(), flagged)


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
    # `summary` (the candidate's own words) is the resume's, word for word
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

    # Per-application filenames, keyed by job posting ID (tracking/
    # names its per-application JSON files the same way -- see
    # ../tracking/README.md). Without this, every call to generate()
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
    # nothing to choose from -- fail before the ~10 min resume call that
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
    if result.resume.error in _NOT_SENT:
        return _discard_rendered(result)

    resume = result.resume.content
    shown = [p.name for p in resume.projects] if isinstance(resume, Resume) else []

    # generate cover letter -- the facts that fit are kept, so the checks compare
    # the letter with exactly what the model saw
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
            role=job_posting.get("title"),
            company=job_posting.get("company"),
        )
    except (PlaywrightError, PyPdfError):
        logger.exception("generate: rendering the cover letter failed")
        Path(cover_letter_path).unlink(missing_ok=True)
        result.cover_letter = WriteResult(path=None, error=WriteError.RENDER_FAILURE)
        return _discard_rendered(result)
    if result.cover_letter.error in _NOT_SENT:
        return _discard_rendered(result)

    # check what the model wrote
    letter = result.cover_letter.content
    if isinstance(letter, CoverLetter):
        review = await _review_letter(
            letter.experience, shown, letter_facts, job_posting, personal.get("location")
        )
        for f in review.flagged:
            logger.warning("generate: dropped from the letter: %r: %s", f["name"], f["sentence"])
        if review.error is None and review.flagged:
            # sentences were dropped: render what's left over the first version
            try:
                result.cover_letter = await render_cover_letter(
                    letter.model_copy(update={"experience": review.experience}),
                    personal,
                    cover_letter_path,
                    job_posting.get("company"),
                )
            except (PlaywrightError, PyPdfError):
                logger.exception("generate: rendering the checked cover letter failed")
                review.error = WriteError.RENDER_FAILURE
        result.cover_letter.flagged = review.flagged
        if review.error is not None:
            result.cover_letter.error = review.error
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
    if result.application.error in _NOT_SENT:
        return _discard_rendered(result)

    return result
