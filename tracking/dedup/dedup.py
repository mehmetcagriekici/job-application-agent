from sourcing.custom_types.posting import Posting
from tracking.custom_types.custom_types import Record, Skip, SkipReason


def dedup(posts: list[Posting], records: list[Record]) -> tuple[list[Posting], list[Skip]]:
    remaining_posts: list[Posting] = []
    skips: list[Skip] = []
    ids = set()
    titles = set()
    requisition_keys = set()
    for record in records:
        ids.add(record['id'])
        titles.add(record['title'])
        requisition_keys.add(record['requisition_key'])
    for post in posts:
        id = post.get('id')
        title = post.get('title')
        requisition_key = post.get('requisition_key')
        if id in ids:
            skips.append(Skip(
                what="duplicate id",
                reason=SkipReason.DUPLICATE_ID,
                detail=f"{id} already exist."
                ))
            continue
        if title in titles:
            skips.append(Skip(
                what="duplicate title",
                reason=SkipReason.DUPLICATE_TITLE,
                detail=f"{title} already exist"
                ))
            continue
        if requisition_key in requisition_keys:
            skips.append(Skip(
                what="duplicate requisition key",
                reason=SkipReason.DUPLICATE_REQUISITION,
                detail=f"{requisition_key} already exist"
                ))
            continue
        remaining_posts.append(post)
    return remaining_posts, skips
