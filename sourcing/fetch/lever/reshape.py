from typing import Any, Literal

from sourcing.custom_types.posting import LeverPosting, Posting
from sourcing.helpers.helpers import parse_epoch


def reshape(company: Any, jobs: list[LeverPosting]) -> list[Posting]:
    new_jobs = []
    if not isinstance(company, dict):
        raise ValueError("bad entry from companies.json")
    if company.get('board') is None or company.get('company') is None:
        raise ValueError("bad entry from companies.json")
    board = company['board']
    company = company['company']
    lever_work_place_types: dict[str, Literal['remote', 'hybrid', 'onsite', 'unknown']] = {
            'remote': 'remote',
            'hybrid': 'hybrid',
            'onsite': 'onsite',
            'unknown': 'unknown',
            }
    for job in jobs:
        id = f"lever:{board}:{job['id']}" if job.get('id') else None
        categories = job.get('categories', {'location': None, 'commitment': None})
        location = categories.get('location')
        employment_type = categories.get('commitment')
        wt = job.get('workplaceType')
        workplace_type = lever_work_place_types.get(wt, 'unknown') if wt is not None else 'unknown'
        description_list = "\n".join([f"{d['text']} {d['content']}" for d in job.get('lists', [])])
        raw_description = job['descriptionPlain'] if job.get('descriptionPlain') is not None else ""
        description = raw_description + "\n" + description_list
        if len(raw_description) == 0 and len(description_list) == 0:
            description = None
        new_job = Posting(
                id=id,
                requisition_key=None,
                ats="lever",
                board=board,
                company=company,
                title=job.get('text'),
                location=location,
                employment_type=employment_type,
                workplace_type=workplace_type,
                description=description,
                url=job.get('hostedUrl'),
                posted_at=parse_epoch(job.get('createdAt')),
                raw=job,
                )
        new_jobs.append(new_job)
    return new_jobs
