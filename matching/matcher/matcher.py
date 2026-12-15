import re

from matching.constants.constants import (
    MATCH_MIN_FACTS,
    MATCH_RRF_THRESHOLD,
    NON_FIT_FACT_IDS,
    NON_FIT_FACT_PREFIXES,
)
from matching.custom_types.custom_types import MatchResult, TitlePreferences
from matching.document_builder.document_builder import (
    build_source_of_truth_documents,
    job_posting_to_query,
)
from matching.hybrid_search.hybrid_search import HybridSearch
from sourcing.custom_types.posting import Posting


# Whether a fact counts as evidence of fit. Not fit: gap and screening-answer
# facts, education, and the logistics preferences (NON_FIT_FACT_PREFIXES /
# NON_FIT_FACT_IDS). tailoring/ uses this same definition to keep those facts
# out of the resume and cover letter, so there's one list, not two.
def is_fit_fact(doc_id: str) -> bool:
    return not doc_id.startswith(NON_FIT_FACT_PREFIXES) and doc_id not in NON_FIT_FACT_IDS


# facts at or above the threshold that count as evidence of fit (is_fit_fact)
def fit_fact_count(rrf_results: list[dict], threshold: float = MATCH_RRF_THRESHOLD) -> int:
    return sum(1 for r in rrf_results if r["rrf_score"] >= threshold and is_fit_fact(r["doc_id"]))


# turns hybrid_search's ranked output into the actual go/no-go verdict
def is_match(
    rrf_results: list[dict],
    threshold: float = MATCH_RRF_THRESHOLD,
    min_facts: int = MATCH_MIN_FACTS,
) -> bool:
    return fit_fact_count(rrf_results, threshold) >= min_facts


# for job titles
def title_matches(title: str, title_preferences: TitlePreferences) -> bool:
    include = title_preferences.get('include', [])
    exclude = title_preferences.get('exclude', [])
    if include:
        include_pattern = r"\b(" + "|".join(re.escape(w) for w in include) + r")\b"
        if re.search(include_pattern, title, re.IGNORECASE) is None:
            return False
    if exclude:
        exclude_pattern = r"\b(" + "|".join(re.escape(w) for w in exclude) + r")\b"
        if re.search(exclude_pattern, title, re.IGNORECASE):
            return False
    return True


# full orchestration: source_of_truth files -> Documents -> hybrid_search -> verdict.
# no caching layer, by design (see matching/README.md) — everything is rebuilt
# fresh on every call.
def evaluate_posting(
    job_posting: Posting,
    source_of_truth_dir: str,
    threshold: float = MATCH_RRF_THRESHOLD,
    min_facts: int = MATCH_MIN_FACTS,
) -> MatchResult:
    documents, title_preferences = build_source_of_truth_documents(source_of_truth_dir)
    title = job_posting['title']
    # never None after sourcing's normalize (it skips postings missing a title)
    if title is None:
        raise ValueError(f"post {job_posting['id']} reached matching without a title")
    if title_preferences is not None and not title_matches(title, title_preferences):
        return {
                "passed": False,
                "matching_fact_count": 0,
                "matching_facts": [],
                "matching_fact_ids": [],
                "results": [],
                "rejected_by": "title_preferences",
               }
    search = HybridSearch(documents)
    query = job_posting_to_query(job_posting)
    results = search.rrf_search(query)

    matching_facts = [r for r in results if r["rrf_score"] >= threshold]

    return {
        "passed": is_match(results, threshold, min_facts),
        # fit facts only -- the pass/fail count and the ranking key for
        # choosing which matched posting to generate for next
        "matching_fact_count": fit_fact_count(results, threshold),
        # every fact at or above the threshold, gap/screening facts included:
        # the generator's input (generate()'s facts) -- tailoring itself keeps
        # gap-governed facts out of the resume/cover letter prompts
        "matching_facts": matching_facts,
        "matching_fact_ids": [r["doc_id"] for r in matching_facts],
        "results": results,
        "rejected_by": None,
    }
