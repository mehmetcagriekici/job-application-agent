from typing import Literal, TypedDict

from pydantic import BaseModel


# shared search shape for job_posting and source_of_truth entries
class Document(BaseModel):
    id: str
    content: str


# job title preferences for source of truth
class TitlePreferences(TypedDict):
    include: list[str]
    exclude: list[str]


# evaluate_posting()'s answer for one posting. It doesn't carry the posting
# itself -- callers keep the (posting, MatchResult) pair together.
# matching_facts / results items are hybrid_search's rrf dicts (doc_id,
# content, bm25_rank, semantic_rank, rrf_score), left as plain dicts for now.
class MatchResult(TypedDict):
    passed: bool
    # fit facts only: the pass/fail count and the ranking key
    matching_fact_count: int
    # every fact at or above the threshold, gap/screening facts included --
    # generate()'s facts
    matching_facts: list[dict]
    matching_fact_ids: list[str]
    results: list[dict]
    # None when the posting was searched; "title_preferences" when the title
    # check rejected it before any search
    rejected_by: Literal["title_preferences"] | None
