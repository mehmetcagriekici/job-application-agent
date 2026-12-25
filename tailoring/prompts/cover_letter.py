from sourcing.custom_types.posting import Posting
from tailoring.write.write import opening_sentence

from ._shared import escape_untrusted, format_facts, format_posting

# The model writes only the parts of the letter that need judgment about this
# posting. The opening sentence, the gaps paragraph (the user's known-gaps.json
# `text`, word for word) and the closing are written by code -- see
# write.py's CoverLetterDraft for why. Since 2026-12-22 there's no "why"
# either: it turned the posting's wording into claims about the candidate in
# every run.
#
# Every live run drifted in the same place: a sentence about no project in
# particular, summing the candidate up ("robust backend infrastructure with
# user-facing functionality", 2026-12-25). Project-by-project sentences stayed
# faithful -- so "experience" is limited to those. Honesty rules are in the system
# prompt, once. The first person is asked for here (2026-12-23) because the
# prompts call the user "the candidate", which once ended up in a letter.
COVER_LETTER_SCHEMA = """{
  "experience": "1-2 short paragraphs"
}"""


# The gaps aren't sent at all: code writes the whole gaps paragraph, including
# which projects used the stack a requirement names (gaps/stack_sentence.py).
def build_cover_letter_prompt(facts: list[dict], job_posting: Posting) -> str:
    opening = opening_sentence(job_posting.get("title"), job_posting.get("company"))

    return f"""Write the experience part of a cover letter for the job posting below, using only the facts given below it.

<job_posting>
{format_posting(job_posting)}
</job_posting>

<facts>
{format_facts(facts)}
</facts>

The letter opens with: "{escape_untrusted(opening)}" "experience" is what follows. The closing, and the candidate's gaps (experience, degree, GPA, visa), are written separately: leave them out. Don't greet, restate the role, or say why the candidate wants the job.

- Write in the first person ("I built..."), never "the candidate".
- Every sentence is about one project named in it or in the sentence before: what it does and how it was built. Start with a project and stop after the last one.
- No sentence about the candidate or the projects in general, at the start, in between, or at the end.
- Say what fits this job first. Keep it short: the whole letter has to fit on one page.

Respond with a JSON object matching exactly this shape:
{COVER_LETTER_SCHEMA}"""
