from sourcing.custom_types.posting import Posting

from ._shared import format_facts, format_posting

# Mirrors ResumeChoice in write/write.py: the model only chooses -- the
# summary, every project's details, the certifications and the skills list are
# copied from profile.json by write_resume() (decided 2026-12-17; the summary
# too since 2026-12-22, after a model-written one ran to the token cap). The
# real schema, resume_choice_schema(), limits the names to the matched ones;
# certifications is left out of it when none matched.
RESUME_SCHEMA = """{
  "projects": ["project name", "..."],
  "certifications": ["certification name", "..."]
}"""


def build_resume_prompt(facts: list[dict], job_posting: Posting) -> str:
    return f"""Choose which of the candidate's projects and certifications go on a one-page resume for the job posting below. You write no text at all: the summary, every project's details, the certifications and the skills list are copied word for word from the candidate's records. You only choose.

<job_posting>
{format_posting(job_posting)}
</job_posting>

<facts>
{format_facts(facts)}
</facts>

"projects": choose 1 to 3 of the projects in the facts above that best show what this posting asks for, most relevant first. Write each name exactly as it appears after "project:" in the facts.

"certifications": include a certification only if it's among the facts above and relevant to this posting, written exactly as it appears after "certification:". If none is listed, leave the field out.

Respond with a JSON object matching exactly this shape:
{RESUME_SCHEMA}"""
