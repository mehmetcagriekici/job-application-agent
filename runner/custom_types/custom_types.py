from typing import TypedDict

from tailoring.write.write import WriteError


# One posting whose generate() call failed, for the end-of-run report -- the
# same shape as sourcing's and tracking's Skip. reason is tailoring's own
# WriteError, not a runner Enum: tailoring already lists every way generation
# fails and groups them (CONTENT_FAILURES, INFRASTRUCTURE_FAILURES, OVERFLOW),
# so what the run did with the posting follows from the reason -- no separate
# outcome field.
class GenerationSkip(TypedDict):
    what: str  # "skipping post {id}"
    reason: WriteError
    detail: str  # e.g. "would exclude", "excluded", "needs review: one-page overflow"


# Raised by run() when generate() hits an infrastructure failure (Ollama down
# or timing out, Chromium crashing): the machine can't work right now, so the
# run ends. No record is written -- the posting comes back next run. reason is
# the WriteError that ended it.
class InfrastructureError(Exception):
    def __init__(self, message: str, reason: WriteError):
        super().__init__(message)
        self.reason = reason
