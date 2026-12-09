from sourcing.custom_types.posting import Posting
from tracking.custom_types.custom_types import Record, Skip, SkipReason
from tracking.helpers.helpers import normalize_string


def dedup(posts: list[Posting], records: list[Record]) -> tuple[list[Posting], list[Skip]]:
    remaining_posts: list[Posting] = []
    skips: list[Skip] = []
    ids = set()
    titles = set()
    requisition_keys = set()
    for record in records:
        ids.add(record['id'])
        titles.add((normalize_string(record['company']), normalize_string(record['title'])))
        if record['requisition_key'] is not None:
            requisition_keys.add((normalize_string(record['company']), record['requisition_key']))
    for post in posts:
        company, post_title = post['company'], post['title']
        if company is None or post_title is None:
            raise ValueError(f"post {post['id']} reached dedup without company or title")
        if post['id'] in ids:
            skips.append(Skip(
                what=f"skipping post {post['id']}",
                reason=SkipReason.DUPLICATE_ID,
                detail="same id as an existing record",
                ))
            continue
        title = (normalize_string(company), normalize_string(post_title))
        if title in titles:
            skips.append(Skip(
                what=f"skipping post {post['id']}",
                reason=SkipReason.DUPLICATE_TITLE,
                detail=f"same company + title as an existing record: {title}",
                ))
            continue
        requisition_key = (normalize_string(company), post['requisition_key'])
        if post['requisition_key'] is not None and requisition_key in requisition_keys:
            skips.append(Skip(
                what=f"skipping post {post['id']}",
                reason=SkipReason.DUPLICATE_REQUISITION,
                detail=f"same company + requisition key as an existing record: {requisition_key}",
                ))
            continue
        remaining_posts.append(post)
        ids.add(post['id'])
        titles.add(title)
        if requisition_key is not None:
            requisition_keys.add(requisition_key)
    return remaining_posts, skips
