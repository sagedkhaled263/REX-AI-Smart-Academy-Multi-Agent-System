"""Run Agent 2 from the terminal:  python -m src.agent2 [--debug] [--no-email]"""
from __future__ import annotations

import argparse

from . import config, pipeline


def main() -> None:
    ap = argparse.ArgumentParser(description="Search for Egypt / Saudi Arabia training tenders.")
    ap.add_argument("--debug", action="store_true", help="print every result found, before filtering")
    ap.add_argument("--no-email", action="store_true", help="store results but do not send the alert email")
    ap.add_argument("--rescan", action="store_true", help="re-read pages the model already judged recently")
    args = ap.parse_args()

    try:
        search_fn, extract_fn, store = pipeline.build_default()
    except RuntimeError as exc:  # missing API key
        raise SystemExit(str(exc))

    def progress(i: int, n: int) -> None:
        print(f"\ranalysing {i}/{n}", end="", flush=True)

    report = pipeline.run(search_fn, extract_fn, store, send_email=(lambda *a, **k: None) if args.no_email else None,
                          progress=progress, rescan=args.rescan)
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
