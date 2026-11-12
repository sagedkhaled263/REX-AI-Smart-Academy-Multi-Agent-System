"""Chat version of the Agent 3 intake form. Same nine questions, same limits, same CurriculumRequest.
The conversation itself is run by src/intake/engine.py; this file only declares the questions."""
from src.agent3.schemas import CurriculumRequest, SkillLevel
from src.intake import engine as e

MAX_HOURS = 500          # same limit as CurriculumRequest.total_hours and the form's number input

_LEVELS = tuple((level.value, level.value) for level in SkillLevel)


def _build(answers: dict) -> CurriculumRequest:
    return CurriculumRequest(
        course_title=answers["course_title"],
        target_audience=answers["target_audience"],
        skill_level=SkillLevel(answers["skill_level"]),
        learning_outcomes=answers["learning_outcomes"],
        total_hours=answers["total_hours"],
        industry=answers.get("industry"),
        country=answers.get("country"),
        framework=answers.get("framework"),
        required_assessments=answers.get("required_assessments"),
    )


def build_intake() -> e.Intake:
    return e.Intake(
        title="Curriculum Research",
        intro=("Hi! I'll ask you a few questions about the course, then research it and draft the "
               "curriculum. You can type **back**, **skip** (optional questions) or **help** at any time."),
        questions=[
            e.Question("course_title", "Course", "What course would you like to create?", e.text(3, 150),
                       hint="For example: Medical Coding Fundamentals"),
            e.Question("target_audience", "Audience", "Who is the target audience?", e.text(3, 200),
                       hint="For example: newly hired nurses with no coding background"),
            e.Question("skill_level", "Skill level", "What is the intended skill level?",
                       e.choice(list(_LEVELS)), options=_LEVELS),
            e.Question("learning_outcomes", "Learning outcomes",
                       "What are the expected learning outcomes?", e.item(), kind="list",
                       hint="For example: Assign ICD-10 codes to common diagnoses"),
            e.Question("total_hours", "Training hours", "How many training hours are available?",
                       e.integer(1, MAX_HOURS), hint=f"A whole number from 1 to {MAX_HOURS}"),
            e.Question("industry", "Industry", "Which industry is this for?", e.text(1, 100),
                       optional=True, hint="For example: Healthcare"),
            e.Question("country", "Country", "Which country?", e.text(1, 100), optional=True,
                       hint="For example: Egypt"),
            e.Question("framework", "Framework", "Is there an industry or accreditation framework to consider?",
                       e.text(1, 150), optional=True, hint="For example: AHIMA, JCI"),
            e.Question("required_assessments", "Assessments",
                       "Are there practical projects or assessments you require?", e.text(1, 400),
                       optional=True),
        ],
        build=_build,
    )