"""Agent 5 data contracts. `Brief` is the answer to the six questions in the spec; `CourseFacts` is what code
copies from the approved Agent 3 curriculum. Neither is ever sent to the LLM as a schema (the writer's output
is plain labelled text, parsed and checked in code), so ordinary Pydantic constraints are fine here."""
from __future__ import annotations

import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import config

Language = Literal["en", "ar"]
_CURRENCY = re.compile(r"[A-Z]{3}")        # ISO 4217 codes are three letters: EGP, USD, SAR ...


class Objective(str, Enum):
    AWARENESS = "awareness"            # people learn the course exists
    LEADS = "leads"                    # people ask for information
    REGISTRATIONS = "registrations"    # people sign up


class Channel(str, Enum):
    """The content types a user can ask for (the 'platforms' question). Headlines, CTA options and the
    strategy are always produced, so they are not choices."""
    SOCIAL_CAPTION = "social_caption"
    AD_COPY = "ad_copy"
    LINKEDIN_POST = "linkedin_post"
    EMAIL = "email"
    WHATSAPP = "whatsapp"


class CourseFacts(BaseModel):
    """The ONLY course facts the writer may use. Built by code from an approved Agent 3 curriculum."""
    course_id: str = Field(min_length=1)           # the Agent 3 thread id
    title: str = Field(min_length=1)
    audience: str = ""                             # who the course was designed for (not the campaign audience)
    level: str = "Not specified"
    total_hours: int = Field(gt=0)
    outcomes: list[str] = []
    module_titles: list[str] = []
    capstone: str = ""
    framework: str | None = None                   # "aligned with", never "accredited by"
    approved: bool


class Brief(BaseModel):
    """The answers to the spec's questions. Same object whether it came from the form or from the chat."""
    course_id: str = Field(min_length=1)                                          # 1. which course
    audience: str = Field(min_length=3, max_length=config.MAX_AUDIENCE_CHARS)     # 2. target audience
    channels: list[Channel] = Field(min_length=1)                                 # 3. platforms
    objective: Objective                                                          # 4. campaign objective
    budget: int | None = Field(default=None, ge=1, le=config.MAX_BUDGET)          # 5. budget, if applicable
    currency: str = config.DEFAULT_CURRENCY
    offer: str | None = Field(default=None, max_length=config.MAX_OFFER_CHARS)    # 6. offer ...
    cta: str | None = Field(default=None, max_length=config.MAX_CTA_CHARS)        #    ... and CTA
    language: Language = "en"                                                     # our addition: copy language

    @field_validator("audience", mode="before")
    @classmethod
    def _tidy_audience(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v

    @field_validator("offer", "cta", mode="before")
    @classmethod
    def _tidy_optional(cls, v):
        if isinstance(v, str):
            v = " ".join(v.split())
            return v or None                       # an empty answer means "not provided"
        return v

    @field_validator("channels")
    @classmethod
    def _unique_channels(cls, v: list[Channel]) -> list[Channel]:
        return list(dict.fromkeys(v))              # choosing a channel twice is harmless: keep the first, in order

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, v):
        code = v.strip().upper() if isinstance(v, str) else v
        if not isinstance(code, str) or not _CURRENCY.fullmatch(code):
            raise ValueError("Currency must be a 3-letter code such as EGP or USD.")
        return code
    


# ---------------------------------------------------------------------------------------------------------
# What the writer produces. Warnings are problems the validators found; a campaign with warnings cannot be
# approved until they are fixed (by editing the text or by regenerating).
class Variation(BaseModel):
    parts: dict[str, str]                  # label -> text, e.g. {"SUBJECT": "...", "BODY": "..."}
    warnings: list[str] = []


class ChannelContent(BaseModel):
    channel: str                           # a ChannelSpec key, including the always-on "headlines"/"cta_options"
    variations: list[Variation] = []
    warnings: list[str] = []               # problems with the SET of variations (wrong count, duplicates, model errors)


class Strategy(BaseModel):
    text: str = ""                         # Markdown
    warnings: list[str] = []


class Campaign(BaseModel):
    brief: Brief
    course: CourseFacts
    strategy: Strategy
    channels: list[ChannelContent]

    def problems(self) -> list[str]:
        """Every outstanding problem, each labelled with where it is."""
        out = [f"Strategy: {w}" for w in self.strategy.warnings]
        for content in self.channels:
            out += [f"{content.channel}: {w}" for w in content.warnings]
            for i, variation in enumerate(content.variations, 1):
                out += [f"{content.channel} / variation {i}: {w}" for w in variation.warnings]
        return out

    @property
    def approvable(self) -> bool:
        """True only when nothing is outstanding and nothing is missing."""
        return not self.problems() and bool(self.strategy.text.strip()) and all(c.variations for c in self.channels)