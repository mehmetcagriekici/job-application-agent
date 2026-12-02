import asyncio
import json
from pathlib import Path

from sourcing.constants.constants import WAIT_TIME
from sourcing.custom_types.posting import Posting, Skip
from sourcing.fetch.ashby.fetch import fetch as ashby_fetch
from sourcing.fetch.ashby.reshape import reshape as ashby_reshape
from sourcing.fetch.greenhouse.fetch import fetch as greenhouse_fetch
from sourcing.fetch.greenhouse.reshape import reshape as greenhouse_reshape
from sourcing.fetch.lever.fetch import fetch as lever_fetch
from sourcing.fetch.lever.reshape import reshape as lever_reshape
from sourcing.normalize.normalize import normalize

adapters = {
        'greenhouse': {
            'fetch': greenhouse_fetch,
            'reshape': greenhouse_reshape,
            },
        'ashby': {
            'fetch': ashby_fetch,
            'reshape': ashby_reshape,
            },
        'lever': {
            'fetch': lever_fetch,
            'reshape': lever_reshape,
            }
        }


async def source(ats: str) -> tuple[list[Posting], list[Skip]]:
    COMPANIES = Path(__file__).parent / "companies.json"
    with open(COMPANIES) as f:
        companies = json.load(f)
    skips: list[Skip] = []
    posts: list[Posting] = []
    if ats not in adapters:
        raise ValueError(f"{ats} not found")
    fetch_fn = adapters[ats]['fetch']
    for c in companies:
        if c['ats'] != ats or not c['enabled']:
            continue
        b = c['board']
        res = await fetch_fn(b)
        # check if skip
        if not isinstance(res, list):
            skips.append(res)
            continue
        # results is the jobs list - reshape after fetch
        reshape = adapters[ats]['reshape']
        reshaped_posts = reshape(c, res)
        normalized_posts, normalized_skips = normalize(reshaped_posts)
        # add skips to normalized skips
        skips += normalized_skips
        posts += normalized_posts
        # breaktime before the next board - to prevent ats 429
        await asyncio.sleep(WAIT_TIME)
    return posts, skips
