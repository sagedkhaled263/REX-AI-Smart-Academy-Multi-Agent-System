"""Data contracts for Agent 4. As in Agent 3, rules the LLM must follow are enforced in
validators.py; the models here validate what the UI and other agents send in."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Language = Literal["en", "ar"]


class ModuleInfo(BaseModel):
    title: str = Field(min_length=1)
    hours: int = Field(ge=0)
    topics: list[str] = []
    practical_exercise: str = ""


class CourseInfo(BaseModel):
    """Everything the documents are based on. Comes from Agent 3, a JSON file, or the manual form."""
    title: str = Field(min_length=3)
    audience: str = Field(min_length=3)
    level: str = "Not specified"
    total_hours: int = Field(gt=0, le=1000)
    objectives: list[str] = []
    prerequisites: list[str] = []
    learning_outcomes: list[str] = Field(min_length=1)
    modules: list[ModuleInfo] = Field(min_length=1)
    assessments: list[str] = []          # "Name (type): description"
    capstone: str = ""
    industry: str | None = None
    country: str | None = None
    framework: str | None = None         # "aligned with", never "accredited by"

    @model_validator(mode="after")
    def _hours_must_add_up(self):
        total = sum(m.hours for m in self.modules)
        if total != self.total_hours:
            raise ValueError(f"Module hours add up to {total}, but total_hours is {self.total_hours}.")
        return self


class DocRequest(BaseModel):
    """The five questions from the brief."""
    doc_type: str                                   # key from doc_types.py
    audience: str = Field(min_length=3)             # who will READ this document
    language: Language = "en"
    output_format: Literal["pdf"] = "pdf"           # MVP: PDF only
    template_id: str = "andalusia_default"
    extra_instructions: str | None = Field(default=None, max_length=1000)


class Section(BaseModel):
    key: str
    heading: str
    body: str
    origin: Literal["code", "llm", "edited"] = "llm"
    warnings: list[str] = []             # problems the validators found; must be fixed before approval


class Document(BaseModel):
    title: str                # "<type name>: <course title>" (file names, email subject)
    type_name: str = ""      # e.g. "Participant Guide" (shown as the cover kicker)
    course_title: str = ""
    doc_type: str
    language: Language
    sections: list[Section]


class Agent4Response(BaseModel):
    thread_id: str
    status: str                          # in_review | approved | failed
    document: Document | None = None
    errors: list[str] = []
    pdf_path: str | None = None
