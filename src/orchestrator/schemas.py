"""The small data types the orchestrator passes around."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal["course_chat", "tender_search", "curriculum", "document", "marketing",
                 "approve", "changes", "answer", "usable_courses", "status", "cancel", "help", "unclear"]
Waiting = Literal["curriculum", "document", "marketing"]
TASK_ORDER = ("curriculum", "document", "marketing")     # a curriculum always comes first: the others are built from it


ANSWER_KEYS = {   # the questions each agent asks (their keys in src/agent3|4|5/intake.py): anything stated in the message fills them
    "curriculum": ("course_title", "target_audience", "skill_level", "learning_outcomes", "total_hours", "industry", "country",
                   "framework", "required_assessments"),
    "document": ("doc_type", "audience", "language", "extra_instructions"),
    "marketing": ("audience", "channels", "objective", "budget", "offer", "cta", "language"),
}


class Detail(BaseModel):
    """One answer the admin already gave inside the request. key is a question key from ANSWER_KEYS."""
    key: str
    value: str


class Plan(BaseModel):
    """What the router thinks the message is. The model only SUGGESTS this; code validates every field."""
    intent: Intent = "unclear"
    tasks: list[Waiting] = Field(default_factory=list)     # ONE message asking for several of these: all of them, in order
    target: Waiting | None = None          # approve / changes: which waiting item is meant
    countries: list[str] = Field(default_factory=list)     # tender_search only
    unknown_countries: list[str] = Field(default_factory=list)   # tender_search: country words we could not match (we ask)
    categories: list[str] = Field(default_factory=list)    # tender_search only
    focus: str = ""                                        # tender_search only
    course_title: str = ""                 # curriculum: "make a curriculum for X"
    doc_type: str = ""                     # document: "participant guide"
    platforms: list[str] = Field(default_factory=list)     # marketing: "linkedin post", "whatsapp", "email" ...
    audience: str = ""                     # curriculum / document / marketing
    language: str = ""                     # document / marketing: English or Arabic
    details: list[Detail] = Field(default_factory=list)    # every other answer the message already contains (never asked again)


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
