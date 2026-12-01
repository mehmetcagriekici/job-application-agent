import html
from typing import Any

from sourcing.custom_types.posting import GreenhousePosting, Posting
from sourcing.helpers.helpers import parse_time


def reshape(company: Any, jobs: list[GreenhousePosting]) -> list[Posting]:
    new_jobs = []
    if not isinstance(company, dict) or company.get('board') is None:
        raise ValueError("bad entry from companies.json")
    board = company['board']
    for job in jobs:
        id = f"greenhouse:{board}:{job['id']}" if job.get('id') else None
        requisition_key = str(job['internal_job_id']) if job.get('internal_job_id') else None
        content = job.get('content')
        description = html.unescape(content) if content is not None else None
        location_name = None
        if job.get('location'):
            if job.get('location').get('name'):
                location_name = job.get('location').get('name')
        new_job = Posting(id=id,
                          ats='greenhouse',
                          board=board,
                          company=job.get('company_name'),
                          title=job.get('title'),
                          location=location_name,
                          employment_type=None,
                          workplace_type='unknown',
                          description=description,
                          url=job.get('absolute_url'),
                          posted_at=parse_time(job.get('first_published')),
                          requisition_key=requisition_key,
                          raw=job,
                          )
        new_jobs.append(new_job)
    return new_jobs
