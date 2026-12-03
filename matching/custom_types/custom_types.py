from typing import TypedDict

from pydantic import BaseModel


# shared search shape for job_posting and source_of_truth entries
class Document(BaseModel):
    id: str
    content: str


# job title preferences for source of truth
class TitlePreferences(TypedDict):
    include: list[str]
    exclude: list[str]
