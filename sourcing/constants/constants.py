REQUIRED_FIELDS = (
        "id",
        "ats",
        "board",
        "company",
        "title",
        "location",
        "description",
        "url",
        "posted_at",
        "raw",
        )

WAIT_TIME = 1.5

# Seconds without new data before a board counts as failed (not for the whole
# download). httpx's default, 5, lost Lever's slow boards on many runs, and with
# them their jobs; a run lasts hours, so waiting costs nothing (2026-12-31).
TIMEOUT = 60
