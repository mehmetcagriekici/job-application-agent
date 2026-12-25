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
# The Nordbridge reruns (2026-10-07, 2026-10-13) drifted in the same places
# each time: a sentence summing up the candidate's stack across projects (it
# added the posting's React), and the two fields dropped since, "why" and
# "stack_gap". Project-by-project sentences stayed faithful -- so "experience" is
# limited to those. It's asked for in the first person (2026-12-23) because the
# prompt calls the user "the candidate", which once ended up in a letter.
COVER_LETTER_SCHEMA = """{
  "experience": "1-2 short paragraphs about specific projects from the facts: what each one is and does, with only the technologies its own fact lists; no sentence summing up the candidate's overall skills or stack"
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

The opening sentence, the closing, and a paragraph about the candidate's gaps are written separately. The letter opens with: "{escape_untrusted(opening)}" -- that sentence is the whole first paragraph, and "experience" is the next one, so don't restate the role or company, don't greet, and don't explain why the candidate wants the job.

The job posting describes the job, not the candidate. Everything "experience" says about the candidate comes from the facts above and nothing else:
- A technology, tool, or area of work ("frontend", "backend", "fullstack", ...) belongs to the candidate only if a fact above names it for the candidate. If the posting asks for something no fact names, leave it out: don't claim it, and don't mention it as missing.
- "experience" describes specific projects, each only with what its own fact says: its own tech and what it actually does. Don't write a sentence that sums up the candidate's overall skills or lists technologies across projects -- name each technology inside the sentence about the project whose fact lists it.
- Never make a claim stronger than its fact: no "extensive", "strong", "solid", "deep", "expert", "experienced", "proven", "production" or "years of" unless a fact says exactly that. Keep every qualifier a fact carries ("experimental", "prototype", "in progress").
- Do not invent numbers, percentages, or outcomes (e.g. performance gains, user counts, cost savings) that aren't present in the facts.
- "experience" doesn't mention the candidate's gaps (experience, degree, GPA, visa) -- they're handled separately.

Write as the candidate, in the first person ("I built...", "my projects"): this text goes into the candidate's own letter, so never write "the candidate".

Match the tone of the posting where the posting itself is direct, rather than defaulting to formal boilerplate. No generic filler ("I am excited to...", "passion for...", "I believe my skills align well..."). Keep it short: the whole letter has to fit on one page.

Every technology you name in "experience" must appear in a fact above for the candidate -- if you can't point to the fact, leave it out.

Respond with a JSON object matching exactly this shape:
{COVER_LETTER_SCHEMA}"""
