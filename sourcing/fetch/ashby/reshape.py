import html
from typing import Any, Literal

from sourcing.custom_types.posting import AshbyPosting, Posting
from sourcing.helpers.helpers import parse_time


def reshape(company: Any, jobs: list[AshbyPosting]) -> list[Posting]:
    new_jobs = []
    if not isinstance(company, dict):
        raise ValueError("bad entry from companies.json")
    if company.get('board') is None or company.get('company') is None:
        raise ValueError("bad entry from companies.json")
    board = company['board']
    company = company['company']
    ashby_workplace_types: dict[str, Literal["remote", "hybrid", "onsite", "unknown"]] = {
            "Remote": 'remote',
            "Hybrid": 'hybrid',
            "OnSite": 'onsite',
            "unknown": 'unknown',
            }
    for job in jobs:
        wt = job.get('workplaceType')
        workplace_type = ashby_workplace_types.get(wt, 'unknown') if wt is not None else 'unknown'
        id = f"ashby:{board}:{job['id']}" if job.get('id') else None
        d_html = job.get('descriptionHtml')
        description = html.unescape(d_html) if d_html is not None else None
        new_job = Posting(
                id=id,
                requisition_key=None,
                ats="ashby",
                board=board,
                company=company,
                title=job.get('title'),
                location=job.get('location'),
                employment_type=job.get('employmentType'),
                workplace_type=workplace_type,
                description=description,
                url=job.get('jobUrl'),
                posted_at=parse_time(job.get('publishedAt')),
                raw=job,
                )
        new_jobs.append(new_job)
    return new_jobs
