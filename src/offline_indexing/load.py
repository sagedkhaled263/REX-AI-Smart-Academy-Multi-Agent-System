"""Step 1 of the offline pipeline: load the 4 raw data files into Python.

No cleaning happens here; every function returns the data as it is in the file.
"""
import csv
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_courses(data_dir: Path = DATA_DIR) -> dict:
    """Return {"meta": {...}, "courses": [...]} from courses.json."""
    with open(data_dir / "JSON" / "courses.json", encoding="utf-8") as f:
        return json.load(f)


def load_instructors(data_dir: Path = DATA_DIR) -> dict:
    """Return {"update_date", "source", "instructors": [...]} from instructors.json."""
    with open(data_dir / "JSON" / "instructors.json", encoding="utf-8") as f:
        return json.load(f)


def load_pricing(data_dir: Path = DATA_DIR) -> dict:
    """Return {"currency", "prices": [...], "promotions": [...], ...} from pricing_promotions.json."""
    with open(data_dir / "JSON" / "pricing_promotions.json", encoding="utf-8") as f:
        return json.load(f)


def load_schedules(data_dir: Path = DATA_DIR) -> list[dict]:
    """Return one dict per row of schedules.csv; empty cells stay as empty strings."""
    with open(data_dir / "schedules.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))



if __name__ == "__main__":
    courses = load_courses()
    instructors = load_instructors()
    pricing = load_pricing()
    schedules = load_schedules()
    print("courses.json      :", len(courses["courses"]), "courses")
    print("instructors.json  :", len(instructors["instructors"]), "instructors")
    print("pricing json      :", len(pricing["prices"]), "prices, currency", pricing["currency"])
    print("schedules.csv     :", len(schedules), "rows")
    print("\nOne record from each file:")
    print("course     :", {k: courses["courses"][0][k] for k in ("course_id", "title_en", "duration_hours", "skill_level")})
    print("instructor :", instructors["instructors"][0])
    print("price      :", pricing["prices"][0])
    print("schedule   :", schedules[0])
