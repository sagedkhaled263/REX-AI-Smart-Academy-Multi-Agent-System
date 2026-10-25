"""Data contracts. `RawExtraction` is what the LLM fills in (no constraints, because structured-output
modes accept only a subset of JSON schema); `Tender` is the validated record we store."""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, field_validator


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


_ANY = {"", "any", "anything", "all", "everything", "no preference", "none", "n/a", "na", "doesn't matter",
        "doesnt matter", "does not matter", "dont care", "don't care", "لا يهم", "أي", "اي", "الكل"}


class SearchPrefs(BaseModel):
    """The user's answers to the brief's discovery questions (section 10, RFP Research Agent).
    Every field empty = "doesn't matter" = search everything, exactly as before."""
    countries: list[str] = Field(default_factory=list)       # Which country should we search in?
    categories: list[str] = Field(default_factory=list)      # Which categories are relevant?
    focus: str = ""                                          # Organizations or sectors to prioritize
    eligibility: str = ""                                    # Eligibility requirements that must be satisfied
    deadline_from: date | None = None                        # Deadline range
    deadline_until: date | None = None

    @field_validator("focus", "eligibility", mode="before")
    @classmethod
    def _doesnt_matter(cls, v):
        text = (v or "").strip()
        return "" if text.lower().rstrip(".!") in _ANY else text

    def is_default(self) -> bool:
        return not (self.countries or self.categories or self.focus or self.eligibility
                    or self.deadline_from or self.deadline_until)

    def describe(self) -> str:
        if self.is_default():
            return "everything (no preferences given)"
        parts = []
        if self.countries:
            parts.append(" + ".join(self.countries))
        if self.categories:
            parts.append(", ".join(self.categories))
        if self.focus:
            parts.append(f"priority: {self.focus}")
        if self.eligibility:
            parts.append(f"eligibility: {self.eligibility}")
        if self.deadline_from or self.deadline_until:
            parts.append(f"deadline {self.deadline_from or '...'} to {self.deadline_until or '...'}")
        return "; ".join(parts)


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
    scope: str = ""                   # what the user asked for, shown with the results
    seen_before: int = 0              # results skipped because the model already judged that page recently
    stopped: str | None = None        # why the run ended early (e.g. daily token limit), if it did
    trace: list[dict] = Field(default_factory=list)  # one row per search result, for the debug view

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1
