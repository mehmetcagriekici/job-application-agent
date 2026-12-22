from sourcing.custom_types.posting import Posting

from ._shared import escape_untrusted, format_facts, format_posting

# Mirrors ResumeChoice in write/write.py: the model only chooses and writes the
# summary -- every project's details, the certifications and the skills list are
# copied from profile.json by write_resume() (decided 2026-12-17). The real schema,
# resume_choice_schema(), limits the names to the matched ones; certifications is
# left out of it when none matched.
RESUME_SCHEMA = """{
  "summary": "2-3 sentences: the candidate's own summary (given above), shortened and tailored to this posting",
  "projects": ["project name", "..."],
  "certifications": ["certification name", "..."]
}"""


# candidate_summary: profile.json's `summary`, written by the candidate. The
# resume summary starts from it instead of being written from scratch -- left
# to write a "professional summary" from a few facts, the model reached for the
# genre's default opener ("Experienced backend engineer...").
def build_resume_prompt(facts: list[dict], job_posting: Posting, candidate_summary: str) -> str:
    return f"""Choose what goes on a one-page resume for the job posting below, and write its summary. You don't write any project's details, the certifications or the skills list: code copies those word for word from the candidate's records. You only choose, and write the summary.

<job_posting>
{format_posting(job_posting)}
</job_posting>

<candidate_summary>
{escape_untrusted(candidate_summary)}
</candidate_summary>

<facts>
{format_facts(facts)}
</facts>

"summary": start from the candidate's own summary above: shorten it to 2-3 sentences and emphasize what's relevant to this posting. Keep its claims and its self-description -- don't add titles, seniority, years, or expertise it doesn't state (no "experienced", "senior", "proven"), and don't add any technology, number, or outcome that neither the candidate's summary nor a fact states. Don't mention education, a degree, a GPA, or years of professional experience: the resume has no place for them.

"projects": choose 1 to 3 of the projects in the facts above that best show what this posting asks for, most relevant first. Write each name exactly as it appears after "project:" in the facts. Each chosen project is printed with all of its bullets, so choose fewer rather than more: the resume has to fit on one page.

"certifications": include a certification only if it's among the facts above and relevant to this posting, written exactly as it appears after "certification:". If none is listed, leave the field out.

Respond with a JSON object matching exactly this shape:
{RESUME_SCHEMA}"""
