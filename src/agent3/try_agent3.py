"""Run the whole Agent 3 pipeline from the terminal. Usage: python try_agent3.py"""
from src.agent3.schemas import CurriculumRequest, SkillLevel
from src.agent3.service import build_default_service

req = CurriculumRequest(
    course_title="Software Testing Fundamentals",
    target_audience="Junior QA engineers",
    skill_level=SkillLevel.BEGINNER,
    learning_outcomes=["Write test cases", "Report defects clearly", "Apply boundary value analysis"],
    total_hours=20,
    framework="ISTQB Foundation Level",
)

svc = build_default_service()
resp = svc.start(req)
print("STATUS:", resp.status)

if resp.status == "failed":
    print("ERRORS:", *resp.errors, sep="\n - ")
else:
    cur = resp.curriculum
    print(f"\n{cur.title}  (sum of hours = {sum(m.hours for m in cur.modules)})")
    for m in cur.modules:
        print(f"  {m.hours:>2}h  {m.title}   cites {m.source_ids}")
    al = resp.alignment
    print(f"\nAlignment: {al.framework}, coverage {al.coverage_percent}%  ({len(al.items)} requirements)")
    for i in al.items:
        print(f"  [{i.status.value:7}] {i.requirement}  <- {i.source}")
    print("\nSources:", *[f"[{s.id}] {s.kind}: {s.url}" for s in resp.sources], sep="\n  ")
    print("\nPDF preview:", svc.preview_pdf(resp.thread_id))