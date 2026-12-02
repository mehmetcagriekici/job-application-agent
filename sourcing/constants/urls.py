def greenhouse_jobs(board: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"


def ashby_jobs(board: str) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{board}"


def lever_jobs(board: str) -> str:
    return f"https://api.lever.co/v0/postings/{board}?mode=json"
