"""Run Agent 2 from the terminal:  python -m src.agent2 [--ask] [--debug] [--no-email]"""
from __future__ import annotations

import argparse
from datetime import date

from . import config, pipeline
from .schemas import SearchPrefs


def _pick(question: str, options: tuple[str, ...]) -> list[str]:
    """Numbered multiple choice. Enter (or anything unclear) = doesn't matter = all."""
    print(f"\n{question}")
    for i, o in enumerate(options, 1):
        print(f"  {i}) {o}")
    raw = input("Numbers separated by commas, or Enter if it doesn't matter: ").strip()
    return [options[int(n) - 1] for n in raw.replace(" ", "").split(",") if n.isdigit() and 0 < int(n) <= len(options)]


def _date(question: str) -> date | None:
    raw = input(f"{question} (YYYY-MM-DD, or Enter if it doesn't matter): ").strip()
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        print("  not a date, ignored")
        return None


def ask() -> SearchPrefs:
    """The brief's discovery questions for the RFP Research Agent."""
    print("Answer what you know. Press Enter for anything that doesn't matter; I will search everything for it.")
    return SearchPrefs(
        countries=_pick("Which country should we search in?", config.COUNTRIES),
        categories=_pick("What educational or training categories are relevant?", config.CATEGORIES),
        focus=input("\nAre there particular organizations or sectors to prioritize? ").strip(),
        eligibility=input("What eligibility requirements must be satisfied? ").strip(),
        deadline_from=_date("\nDeadline range: from"), deadline_until=_date("Deadline range: until"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Search for Egypt / Saudi Arabia training tenders.")
    ap.add_argument("--debug", action="store_true", help="print every result found, before filtering")
    ap.add_argument("--no-email", action="store_true", help="store results but do not send the alert email")
    ap.add_argument("--rescan", action="store_true", help="re-read pages the model already judged recently")
    ap.add_argument("--ask", action="store_true", help="ask the discovery questions first (Enter = doesn't matter)")
    ap.add_argument("--country", action="append", choices=config.COUNTRIES, help="repeatable; default: both")
    ap.add_argument("--category", action="append", choices=config.CATEGORIES, help="repeatable; default: all")
    ap.add_argument("--focus", default="", help="organizations or sectors to prioritize")
    ap.add_argument("--eligibility", default="", help="eligibility requirements that must be satisfied")
    ap.add_argument("--deadline-from", type=date.fromisoformat, help="YYYY-MM-DD")
    ap.add_argument("--deadline-until", type=date.fromisoformat, help="YYYY-MM-DD")
    args = ap.parse_args()

    prefs = ask() if args.ask else SearchPrefs(
        countries=args.country or [], categories=args.category or [], focus=args.focus,
        eligibility=args.eligibility, deadline_from=args.deadline_from, deadline_until=args.deadline_until)
    print(f"\nSearching for: {prefs.describe()}")

    try:
        search_fn, extract_fn, store = pipeline.build_default()
    except RuntimeError as exc:  # missing API key
        raise SystemExit(str(exc))

    def progress(i: int, n: int) -> None:
        print(f"\ranalysing {i}/{n}", end="", flush=True)

    report = pipeline.run(search_fn, extract_fn, store, send_email=(lambda *a, **k: None) if args.no_email else None,
                          progress=progress, rescan=args.rescan, prefs=prefs)
    print(f"\n\n{len(report.new)} new tender(s) from {report.analyzed} analysed of {report.searched} found. "
          f"Email: {'skipped (--no-email)' if args.no_email else report.email}.")
    if report.seen_before:
        print(f"Skipped, already judged in the last {config.SEEN_TTL_DAYS} days: {report.seen_before} (use --rescan to re-read)")
    if report.rejected:
        print("Filtered out:", ", ".join(f"{k} ({v})" for k, v in report.rejected.items()))
    if report.stopped:
        print(f"STOPPED EARLY: {report.stopped}. The remaining results were not analysed.")
    for t in report.new:
        print(f"  NEW  {t.country} | {t.deadline or 'no deadline'} | {t.title}\n       {t.submission_url}")
    for e in report.errors:
        print("  WARN", e[:200])
    if args.debug:
        print("\nAll results found:")
        for r in report.trace:
            print(f"  [{r['verdict']}] {r.get('title') or r['page title']}"
                  f"\n      {r.get('country')} | deadline {r.get('deadline')} | tender={r.get('is_tender')} "
                  f"relevant={r.get('is_relevant')}\n      {r['url']}")


if __name__ == "__main__":
    main()
