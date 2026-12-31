import httpx

from sourcing.constants.constants import TIMEOUT
from sourcing.constants.urls import lever_jobs
from sourcing.custom_types.posting import LeverPosting, Skip, SkipReason


async def fetch(board: str) -> list[LeverPosting] | Skip:
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        try:
            r = await client.get(lever_jobs(board))
            r.raise_for_status()
            body = r.json()
            if not isinstance(body, list):
                return Skip(what=board, reason=SkipReason.FETCH_FAILED, detail="no job list")
            return body
        except httpx.HTTPError:
            return Skip(what=board, reason=SkipReason.FETCH_FAILED, detail="http error")
        except ValueError:
            return Skip(what=board, reason=SkipReason.FETCH_FAILED, detail="invalid json")
