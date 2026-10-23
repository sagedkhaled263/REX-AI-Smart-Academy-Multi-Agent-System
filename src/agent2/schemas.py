"""Data contracts. `RawExtraction` is what the LLM fills in (no constraints, because structured-output
modes accept only a subset of JSON schema); `Tender` is the validated record we store."""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class RawExtraction(BaseModel):
    """LLM output for ONE search result. Dates are ISO strings (YYYY-MM-DD) or null."""
    is_tender: bool                 # a real RFP / RFQ / tender / call for proposals notice
    is_relevant: bool               # about training / education / IT training / digital transformation...
    is_open: bool = True            # false when the text says closed / awarded / cancelled / no longer accepting bids
    title: str | None = None
    organization: str | None = None
    country: str | None = None      # country of the issuer / place of delivery, as stated in the text
    deadline: str | None = None
    publication_date: str | None = None
    eligibility: str | None = None
    category: str | None = None
    documents: list[str] = []       # document names or links that appear in the text
    summary: str | None = None      # 2-3 sentences, English
    qualification: str | None = None         # likely | possible | unlikely | unknown
    qualification_reason: str | None = None


class Status(str, Enum):
    FLAGGED = "flagged_for_review"  # Egypt: needs review immediately
    MONITORED = "monitored"         # Saudi Arabia: in the monitored pipeline
    REVIEWED = "reviewed"
    APPLYING = "applying"
    DISMISSED = "dismissed"


class Tender(BaseModel):
    title: str
    organization: str
    country: str                      # always one of config.COUNTRIES
    deadline: date | None = None
    publication_date: date | None = None
    eligibility: str = "Not stated"
    category: str
    submission_url: str               # the page we found it on (set by code, never by the LLM)
    documents: list[str] = Field(default_factory=list)
    summary: str
    qualification: str = "unknown"    # likely | possible | unlikely | unknown
    qualification_reason: str = ""
    status: Status
    fingerprint: str = ""
    discovered_at: str = ""           # ISO date
    query: str = ""                   # the search query that found it (traceability)


class RunReport(BaseModel):
    searched: int = 0                 # results fetched
    analyzed: int = 0
    new: list[Tender] = Field(default_factory=list)
    rejected: dict[str, int] = Field(default_factory=dict)  # reason -> count
    errors: list[str] = Field(default_factory=list)
    email: str = "not configured"
    seen_before: int = 0              # results skipped because the model already judged that page recently
    stopped: str | None = None        # why the run ended early (e.g. daily token limit), if it did
    trace: list[dict] = Field(default_factory=list)  # one row per search result, for the debug view

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1
