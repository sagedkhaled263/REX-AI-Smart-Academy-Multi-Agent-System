"""What Agent 1's service returns to the UI and to the orchestrator."""
from pydantic import BaseModel, Field


class Agent1Response(BaseModel):
    thread_id: str
    reply: str
    search_query: str = ""
    filters: dict = Field(default_factory=dict)      # filters used in the search
    courses: list[str] = Field(default_factory=list)  # course ids the answer was based on
    chunk_ids: list[str] = Field(default_factory=list)
    turns: int = 0                                   # messages in the conversation so far
