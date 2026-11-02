"""Shared test data for Agent 5: a course, a brief, good channel answers and a scripted fake model."""
from src.agent5.schemas import Brief, CourseFacts

COURSE = CourseFacts(course_id="t1", title="Medical Coding Basics", audience="Nurses", level="Beginner",
                     total_hours=30, outcomes=["Assign ICD-10 codes", "Read a chart"],
                     module_titles=["Anatomy", "Coding Rules", "Practice Lab"], capstone="Code a chart",
                     framework="AHIMA", approved=True)


def brief(**kw) -> Brief:
    data = dict(course_id="t1", audience="Newly hired nurses", channels=["whatsapp"], objective="registrations")
    data.update(kw)
    return Brief(**data)


WA_GOOD = ["Learn medical coding in 30 hours with hands-on practice, built for newly hired nurses.",
           "New to medical coding? Build practical chart-reading skills across 3 modules.",
           "Turn your nursing experience into coding skills with a practical course aligned with AHIMA."]


def fmt(label: str, texts: list[str]) -> str:
    """The answer a well-behaved model would give for a one-part channel."""
    return "\n".join(f"### {i}\n{label}: {t}" for i, t in enumerate(texts, 1))


WA_ANSWER = fmt("BODY", WA_GOOD)
HEADLINES = fmt("HEADLINE", ["Start coding your career", "Medical coding made practical", "From chart to code",
                             "Skills nurses can use", "Learn coding step by step"])
CTAS = fmt("CTA", ["Register today", "Ask us about the course", "Join the next group"])
STRATEGY = ("## Goal\nRaise registrations for Medical Coding Basics among newly hired nurses.\n\n"
            "## Message\nPractical, step by step coding skills.\n\n"
            "## Channel plan\nShare the WhatsApp message with your contacts.\n\n"
            "## Timeline\nWeek 1-2: send variation 1 to half of your contacts and variation 2 to the other half. "
            "Week 3: send the best performing message to everyone.\n\n"
            "## Measuring results\nCompare replies and sign-ups for each variation and keep the stronger one.")


class Scripted:
    """A fake model. Returns the answers in order (the last one repeats). An Exception instance is raised."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def router(**by_marker):
    """A fake model that answers according to what the prompt asks for: marker text in the user prompt."""
    def call(system: str, user: str) -> str:
        for marker, answer in by_marker.items():
            if marker.replace("_", " ") in user:
                return answer
        raise AssertionError("no scripted answer for this prompt:\n" + user[:300])
    return call