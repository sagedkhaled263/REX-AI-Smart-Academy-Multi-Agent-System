"""The "approved templates": for every document type, the fixed list of sections and what each
must contain. STRUCTURE is decided here, in code; the LLM only writes the body text of 'llm' sections.
Facts (hours, modules, outcomes) come from 'code' sections built directly from the course data."""
from __future__ import annotations

from dataclasses import dataclass, field


def T(en: str, ar: str) -> dict[str, str]:
    return {"en": en, "ar": ar}


@dataclass(frozen=True)
class SectionSpec:
    key: str
    title: dict[str, str]
    # kind: "llm" (model writes it) | "module_chapter" (one llm section per module)
    #       | code kinds: facts, objectives, outcomes, prerequisites, modules_table, assessments, capstone
    kind: str = "llm"
    guidance: str = ""
    min_words: int = 40
    max_words: int = 450
    lists_modules: bool = False       # text must mention every module title
    min_items: int = 0                # numbered items required (question banks)
    needs_answers: bool = False       # every item needs an answer
    chapter_prefix: dict[str, str] = field(default_factory=lambda: T("Module", "الوحدة"))


@dataclass(frozen=True)
class DocTypeSpec:
    key: str
    name: dict[str, str]
    purpose: str
    sections: tuple[SectionSpec, ...]
    mvp: bool = False                 # fully covered by the test-suite and the MVP demo


CODE_KINDS = {"facts", "objectives", "outcomes", "prerequisites", "modules_table", "assessments", "capstone"}

_NO_INVENTING = ("Do not invent prices, dates, budgets, instructor names or venues; "
                 "use a placeholder such as [To be confirmed] when the course data does not say.")

_TABLE = "Write the answer as one Markdown table (header row, separator row, then rows)."

SPECS: tuple[DocTypeSpec, ...] = (
    DocTypeSpec(
        "course_description", T("Course Description", "وصف الدورة"),
        "A short public-facing description that helps a prospective participant decide whether to enrol.",
        (
            SectionSpec("glance", T("Course at a Glance", "نظرة سريعة على الدورة"), kind="facts"),
            SectionSpec("overview", T("Overview", "نبذة عن الدورة"),
                        guidance="Two short paragraphs: what the course covers and why it matters for the audience. "
                                 "Stay faithful to the course data. " + _NO_INVENTING,
                        min_words=60, max_words=220),
            SectionSpec("who", T("Who Should Attend", "الفئة المستهدفة"),
                        guidance="Describe the ideal participant and what they should already know, in 3-5 bullet points.",
                        min_words=25, max_words=150),
            SectionSpec("objectives", T("Objectives", "الأهداف"), kind="objectives"),
            SectionSpec("outcomes", T("Learning Outcomes", "مخرجات التعلم"), kind="outcomes"),
            SectionSpec("content", T("Course Content", "محتوى الدورة"), kind="modules_table"),
            SectionSpec("assessment", T("Assessment", "التقييم"),
                        guidance="Explain how participants are assessed, using only the assessments listed in the course data.",
                        min_words=25, max_words=150),
        ), mvp=True),
    DocTypeSpec(
        "course_proposal", T("Course Proposal", "مقترح الدورة"),
        "A proposal for decision makers who must approve running this course.",
        (
            SectionSpec("summary", T("Executive Summary", "الملخص التنفيذي"),
                        guidance="One page: the course, who it is for, and what the organisation gains. " + _NO_INVENTING,
                        min_words=80, max_words=250),
            SectionSpec("need", T("Need and Rationale", "الحاجة والمبررات"),
                        guidance="Why this course is needed for this audience and industry. Do not cite statistics or "
                                 "sources that are not in the course data.",
                        min_words=80, max_words=250),
            SectionSpec("objectives", T("Objectives", "الأهداف"), kind="objectives"),
            SectionSpec("outcomes", T("Learning Outcomes", "مخرجات التعلم"), kind="outcomes"),
            SectionSpec("delivery", T("Delivery Plan", "خطة التنفيذ"), kind="modules_table"),
            SectionSpec("approach", T("Assessment Approach", "منهجية التقييم"),
                        guidance="How learning is assessed, based only on the course data.", min_words=40, max_words=200),
            SectionSpec("requirements", T("Resources and Requirements", "الموارد والمتطلبات"),
                        guidance="Rooms, equipment, software and instructor profile needed. Where the data is silent, "
                                 "list reasonable needs as 'Proposed' and mark costs as [To be confirmed].",
                        min_words=40, max_words=220),
            SectionSpec("next", T("Next Steps", "الخطوات التالية"),
                        guidance="3-5 concrete next steps to approve and schedule the course, without dates.",
                        min_words=25, max_words=120),
        )),
    DocTypeSpec(
        "curriculum_pdf", T("Curriculum", "المنهج الدراسي"),
        "The formal curriculum record. Built entirely from the course data, no generated text.",
        (
            SectionSpec("glance", T("Course at a Glance", "نظرة سريعة على الدورة"), kind="facts"),
            SectionSpec("prereq", T("Prerequisites", "المتطلبات المسبقة"), kind="prerequisites"),
            SectionSpec("objectives", T("Objectives", "الأهداف"), kind="objectives"),
            SectionSpec("outcomes", T("Learning Outcomes", "مخرجات التعلم"), kind="outcomes"),
            SectionSpec("content", T("Course Content", "محتوى الدورة"), kind="modules_table"),
            SectionSpec("assessments", T("Assessments", "التقييمات"), kind="assessments"),
            SectionSpec("capstone", T("Capstone Project", "المشروع الختامي"), kind="capstone"),
        ), mvp=True),
    DocTypeSpec(
        "participant_guide", T("Participant Guide", "دليل المشارك"),
        "A study guide handed to participants; one chapter per module.",
        (
            SectionSpec("welcome", T("Welcome", "مرحبًا بكم"),
                        guidance="Welcome the participants, say what the course will help them achieve and how it is organised.",
                        min_words=60, max_words=200),
            SectionSpec("outcomes", T("Learning Outcomes", "مخرجات التعلم"), kind="outcomes"),
            SectionSpec("chapter", T("Module", "الوحدة"), kind="module_chapter",
                        guidance="Write the learner's chapter for the focus module: a short introduction, one subsection "
                                 "per topic with a clear explanation, the practical exercise described step by step, "
                                 "and 3 key takeaways. Use only the module's topics and exercise from the course data.",
                        min_words=120, max_words=450),
            SectionSpec("assessment", T("Assessment Information", "معلومات التقييم"),
                        guidance="Tell participants how they will be assessed, using only the assessments in the data.",
                        min_words=30, max_words=150),
            SectionSpec("tips", T("Tips for Success", "نصائح للنجاح"),
                        guidance="5 practical study tips for this course and level.", min_words=40, max_words=180),
        ), mvp=True),
    DocTypeSpec(
        "instructor_guide", T("Instructor Guide", "دليل المدرب"),
        "A facilitation guide for the instructor; one chapter per module.",
        (
            SectionSpec("overview", T("Overview for the Instructor", "نظرة عامة للمدرب"),
                        guidance="Summarise the course, its audience and level, and the instructor's role.",
                        min_words=60, max_words=220),
            SectionSpec("prep", T("Preparation Checklist", "قائمة التحضير"),
                        guidance="A checklist (bullets) of what to prepare before the course. " + _NO_INVENTING,
                        min_words=40, max_words=200),
            SectionSpec("chapter", T("Module", "الوحدة"), kind="module_chapter",
                        guidance="Teaching notes for the focus module: suggested timing that adds up to the module's hours, "
                                 "how to introduce each topic, how to run the practical exercise, 3 discussion questions "
                                 "and common mistakes to watch for. Use only the module data.",
                        min_words=120, max_words=450),
            SectionSpec("assessment", T("Assessment Notes", "ملاحظات التقييم"),
                        guidance="How to administer and mark the assessments listed in the course data.",
                        min_words=40, max_words=180),
        )),
    DocTypeSpec(
        "presentation_outline", T("Presentation Outline", "مخطط العرض التقديمي"),
        "A slide-by-slide outline the instructor can turn into slides.",
        (
            SectionSpec("agenda", T("Title and Agenda", "العنوان وجدول الأعمال"),
                        guidance="A title slide line and an agenda slide that lists every module title.",
                        min_words=30, max_words=150, lists_modules=True),
            SectionSpec("slides", T("Module", "الوحدة"), kind="module_chapter",
                        guidance="3-5 slides for the focus module. For each slide write 'Slide N: title' followed by "
                                 "3-5 short bullets. Use only the module's topics and exercise.",
                        min_words=60, max_words=350),
            SectionSpec("summary", T("Summary and Q&A", "الخلاصة والأسئلة"),
                        guidance="A summary slide and a Q&A slide with 3 prompts for discussion.",
                        min_words=30, max_words=150),
        )),
    DocTypeSpec(
        "question_bank", T("Question Bank", "بنك الأسئلة"),
        "A bank of assessment questions with answers, grouped by module.",
        (
            SectionSpec("module_questions", T("Questions", "أسئلة"), kind="module_chapter",
                        guidance="Write exactly 5 multiple-choice questions for the focus module. Number them 1. to 5. "
                                 "Give four options A-D for each and end each question with a line 'Answer: X'. "
                                 "Base every question on the module's topics only.",
                        min_words=80, max_words=500, min_items=5, needs_answers=True,
                        chapter_prefix=T("Questions: Module", "أسئلة الوحدة")),
            SectionSpec("final", T("Final Review Questions", "أسئلة المراجعة النهائية"),
                        guidance="Write exactly 5 short-answer questions covering the whole course, numbered 1. to 5., "
                                 "each followed by a line 'Answer: ...' with a model answer.",
                        min_words=80, max_words=450, min_items=5, needs_answers=True),
        ), mvp=True),
    DocTypeSpec(
        "assessment_rubrics", T("Assessment Rubrics", "معايير التقييم"),
        "Scoring rubrics for the assessments and the capstone project.",
        (
            SectionSpec("overview", T("Rubric Overview", "نظرة عامة على معايير التقييم"),
                        guidance="Explain how the rubrics are used and what the performance levels mean.",
                        min_words=40, max_words=160),
            SectionSpec("scale", T("Grading Scale", "سلّم الدرجات"),
                        guidance="Propose a grading scale (labelled 'Proposed'). " + _TABLE,
                        min_words=20, max_words=160),
            SectionSpec("capstone", T("Capstone Project Rubric", "معيار تقييم المشروع الختامي"),
                        guidance="Criteria in rows and four performance levels in columns, with a short descriptor in "
                                 "each cell. " + _TABLE, min_words=60, max_words=350),
            SectionSpec("assessments", T("Assessments Rubric", "معيار تقييم الاختبارات والأنشطة"),
                        guidance="A rubric for the assessments listed in the course data. " + _TABLE,
                        min_words=60, max_words=350),
        )),
    DocTypeSpec(
        "capstone_brief", T("Capstone Project Brief", "وصف المشروع الختامي"),
        "The brief participants receive for the final project.",
        (
            SectionSpec("overview", T("Project Overview", "نظرة عامة على المشروع"),
                        guidance="What the project is and what it demonstrates. Start from the capstone in the course data.",
                        min_words=50, max_words=200),
            SectionSpec("problem", T("Problem Statement", "وصف المشكلة"),
                        guidance="A realistic scenario for the audience and industry that participants must solve.",
                        min_words=60, max_words=250),
            SectionSpec("deliverables", T("Deliverables", "المخرجات المطلوبة"),
                        guidance="A numbered list of what must be submitted.", min_words=30, max_words=180),
            SectionSpec("timeline", T("Timeline", "الجدول الزمني"),
                        guidance="Phases of the project using relative time (for example 'first 2 hours'), no calendar dates.",
                        min_words=30, max_words=160),
            SectionSpec("criteria", T("Evaluation Criteria", "معايير التقييم"),
                        guidance="Criteria with proposed weights that add up to 100%. " + _TABLE,
                        min_words=40, max_words=250),
            SectionSpec("submission", T("Submission Guidelines", "إرشادات التسليم"),
                        guidance="Format, file types and how to submit. Use [To be confirmed] for the submission channel.",
                        min_words=25, max_words=150),
        )),
    DocTypeSpec(
        "outcomes_assessment_plan", T("Learning Outcomes and Assessment Plan", "مخرجات التعلم وخطة التقييم"),
        "A plan showing how each learning outcome is assessed.",
        (
            SectionSpec("outcomes", T("Learning Outcomes", "مخرجات التعلم"), kind="outcomes"),
            SectionSpec("mapping", T("Assessment Methods per Outcome", "طرق التقييم لكل مخرج"),
                        guidance="For every learning outcome give the module(s) that teach it and the assessment that "
                                 "measures it, using only module titles and assessments from the course data. " + _TABLE,
                        min_words=60, max_words=400, lists_modules=True),
            SectionSpec("assessments", T("Assessments", "التقييمات"), kind="assessments"),
            SectionSpec("passing", T("Passing Criteria (Proposed)", "معايير النجاح (مقترحة)"),
                        guidance="Propose passing criteria and clearly label them as proposals for approval.",
                        min_words=30, max_words=160),
        )),
)

_BY_KEY = {s.key: s for s in SPECS}


def get_spec(key: str) -> DocTypeSpec:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise ValueError(f"Unknown document type '{key}'. Available: {sorted(_BY_KEY)}") from None
