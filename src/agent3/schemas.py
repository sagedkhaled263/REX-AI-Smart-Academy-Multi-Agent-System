"""Contracts shared with the orchestrator. Constraints the LLM must obey are NOT expressed
here (Field(gt=0) etc.) because LLM structured-output modes (Groq strict mode, for example) accept only a
subset of JSON-schema keywords; validators.py enforces them in code instead."""
from enum import Enum

from pydantic import BaseModel, Field, computed_field


class SkillLevel(str, Enum):
    BEGINNER = "Beginner"
    INTERMEDIATE = "Intermediate"
    ADVANCED = "Advanced"


class CurriculumRequest(BaseModel):
    """The intake questions. Never sent to the LLM as a schema, so constraints are fine."""
    course_title: str = Field(min_length=3)
    target_audience: str = Field(min_length=3)
    skill_level: SkillLevel
    learning_outcomes: list[str] = Field(min_length=1)
    total_hours: int = Field(gt=0, le=500)
    industry: str | None = None              # e.g. "Healthcare", "Banking": steers the search
    country: str | None = None               # e.g. "Egypt": steers the search
    framework: str | None = None             # industry / accreditation framework to consider
    required_assessments: str | None = None  # projects and assessments wanted


class SourceRef(BaseModel):
    """One web page the research step actually retrieved. Created by code, never by the LLM."""
    id: str            # "S1", "S2", ... stable for the life of a curriculum
    kind: str          # "topic" (about the course subject) | "framework" (about the standard)
    title: str
    url: str
    snippet: str       # text passed to the model
    retrieved_at: str  # ISO date


class Module(BaseModel):
    title: str
    hours: int
    topics: list[str]
    practical_exercise: str
    covers_outcomes: list[int]  # 0-based indexes into Curriculum.learning_outcomes
    source_ids: list[str]       # web sources this module is based on, e.g. ["S1", "S4"]


class Assessment(BaseModel):
    name: str
    type: str  # quiz | lab | project | exam
    description: str


class Curriculum(BaseModel):
    title: str
    objectives: list[str]
    target_audience: str
    prerequisites: list[str]
    learning_outcomes: list[str]
    modules: list[Module]
    assessments: list[Assessment]
    capstone_project: str


class AlignmentStatus(str, Enum):
    COVERED = "covered"
    PARTIAL = "partial"
    MISSING = "missing"


class AlignmentItem(BaseModel):
    requirement: str
    status: AlignmentStatus
    evidence: str | None  # module title that covers it; None when missing
    note: str
    source: str           # id of the web source the requirement was taken from
    quote: str            # the verbatim text from that source


class AlignmentReport(BaseModel):
    framework: str
    items: list[AlignmentItem]
    summary_note: str | None = None
    disclaimer: str = (
        "Proposed alignment only. This does not mean the course is officially "
        "accredited by, or endorsed by, the framework named above."
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def coverage_percent(self) -> float:
        """covered = 1, partial = 0.5, missing = 0. Computed in code, never by the LLM."""
        if not self.items:
            return 0.0
        score = sum({"covered": 1.0, "partial": 0.5, "missing": 0.0}[i.status.value] for i in self.items)
        return round(100 * score / len(self.items), 1)

    @property
    def missing(self) -> list[AlignmentItem]:
        return [i for i in self.items if i.status == AlignmentStatus.MISSING]


class Agent3Response(BaseModel):
    """What the orchestrator and the UI receive."""
    thread_id: str
    status: str  # in_review | approved | failed
    curriculum: Curriculum | None = None
    alignment: AlignmentReport | None = None
    errors: list[str] = []
    pdf_path: str | None = None
    sources: list[SourceRef] = []