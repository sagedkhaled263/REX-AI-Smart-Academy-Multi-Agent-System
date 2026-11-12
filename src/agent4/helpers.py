"""Shared test data and a fake section writer (no network, no keys)."""
from src.agent4.builder import WriterInput
from src.agent4.schemas import CourseInfo, DocRequest, ModuleInfo

COURSE = CourseInfo(
    title="Software Testing Fundamentals", audience="Junior QA engineers", level="Beginner", total_hours=20,
    objectives=["Understand the testing process", "Design effective test cases"],
    prerequisites=["Basic computer skills"],
    learning_outcomes=["Write test cases", "Report defects clearly"],
    modules=[ModuleInfo(title="Foundations of Testing", hours=8, topics=["Testing principles", "Test levels"],
                        practical_exercise="Review a requirements document"),
             ModuleInfo(title="Test Design Techniques", hours=12, topics=["Equivalence partitioning", "Boundary values"],
                        practical_exercise="Design tests for a login form")],
    assessments=["Quiz (quiz): short knowledge check", "Project (project): test a sample app"],
    capstone="Test a small web application and report the defects found.", framework="ISTQB Foundation Level")


def req(doc_type="course_description", language="en", **kw) -> DocRequest:
    return DocRequest(doc_type=doc_type, audience="Prospective participants", language=language, **kw)


AR_WORDS = "هذا نص تجريبي يصف محتوى الدورة التدريبية ويوضح الأهداف والمخرجات للمشاركين بشكل واضح ومنظم "


def fake_text(w: WriterInput) -> str:
    """Produces text that satisfies the validators for any section."""
    base = (AR_WORDS if w.language == "ar" else "This is sample text describing the course content clearly for readers. ")
    n_words = w.spec.min_words + 10
    body = " ".join((base.split() * (n_words // len(base.split()) + 1))[:n_words])
    if w.spec.min_items:
        items = "\n".join(f"{i}. Question {i} about the module?\nAnswer: B" if w.language == "en"
                          else f"{i}. سؤال {i} عن الوحدة؟\nالإجابة: ب" for i in range(1, w.spec.min_items + 1))
        body = f"{body}\n\n{items}"
    if w.spec.lists_modules:
        body += "\n\n" + "\n".join(f"- {m.title}" for m in w.course.modules)
    return body


class RecordingWriter:
    def __init__(self, fn=fake_text):
        self.fn, self.calls = fn, []

    def __call__(self, w: WriterInput) -> str:
        self.calls.append(w)
        return self.fn(w)
