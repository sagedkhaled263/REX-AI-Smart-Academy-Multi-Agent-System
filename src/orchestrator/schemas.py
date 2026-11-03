"""The small data types the orchestrator passes around."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal["course_chat", "tender_search", "curriculum", "document", "marketing",
                 "approve", "changes", "status", "cancel", "help", "unclear"]
Waiting = Literal["curriculum", "document", "marketing"]


class Plan(BaseModel):
    """What the router thinks the message is. The model only SUGGESTS this; code validates every field."""
    intent: Intent = "unclear"
    target: Waiting | None = None          # approve / changes: which waiting item is meant
    countries: list[str] = Field(default_factory=list)     # tender_search only
    categories: list[str] = Field(default_factory=list)    # tender_search only
    focus: str = ""                                        # tender_search only
    course_title: str = ""                 # curriculum: "make a curriculum for X"
    doc_type: str = ""                     # document: "participant guide"
    platforms: list[str] = Field(default_factory=list)     # marketing: "linkedin post", "whatsapp", "email" ...
    audience: str = ""                     # curriculum / document / marketing
    language: str = ""                     # document / marketing: English or Arabic


class JobInfo(BaseModel):
    agent: Waiting
    thread_id: str
    title: str
    status: str = "in_review"


class Artifact(BaseModel):
    label: str
    path: str


class Reply(BaseModel):
    """What the UI shows after one message."""
    text: str
    session_id: str = ""
    agent: str | None = None               # which agent (or step) produced the text
    waiting: list[JobInfo] = Field(default_factory=list)   # items still waiting for the admin after this message
    artifacts: list[Artifact] = Field(default_factory=list)  # files to download (approved PDFs)
    in_flow: bool = False                  # True while the admin is answering a list of questions
