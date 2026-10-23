"""SQLite storage: the searchable tender database behind the dashboard."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import config
from .schemas import Status, Tender

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tenders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fingerprint TEXT UNIQUE NOT NULL,
  title TEXT, organization TEXT, country TEXT, deadline TEXT, publication_date TEXT,
  eligibility TEXT, category TEXT, submission_url TEXT, documents TEXT, summary TEXT,
  qualification TEXT, qualification_reason TEXT, status TEXT, discovered_at TEXT, query TEXT,
  alerted INTEGER DEFAULT 0
)"""

_SEEN_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_urls (
  url TEXT PRIMARY KEY, verdict TEXT, seen_at TEXT
)"""


class TenderStore:
    def __init__(self, path: Path | str = config.DB_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)  # Streamlit uses several threads
        self.db.row_factory = sqlite3.Row
        self.db.execute(_SCHEMA)
        self.db.execute(_SEEN_SCHEMA)
        self.db.commit()

    def seen_urls(self, today: str, ttl_days: int = config.SEEN_TTL_DAYS) -> dict[str, str]:
        """url -> what happened to it, for pages judged within ttl_days. Stored tenders expire too: one URL can be
        a listing page that holds more tenders than the one we stored from it."""
        seen = {url: "already stored as a tender" for (url,) in self.db.execute(
            "SELECT submission_url FROM tenders WHERE julianday(?) - julianday(discovered_at) < ?", (today, ttl_days))}
        for url, verdict in self.db.execute(
                "SELECT url, verdict FROM seen_urls WHERE julianday(?) - julianday(seen_at) < ?", (today, ttl_days)):
            seen.setdefault(url, verdict)
        return seen

    def mark_seen(self, url: str, verdict: str, today: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO seen_urls (url, verdict, seen_at) VALUES (?,?,?)",
                        (url, verdict, today))
        self.db.commit()

    def fingerprints(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT fingerprint FROM tenders")]

    def add(self, t: Tender) -> bool:
        """Inserts; returns False when the fingerprint already exists."""
        try:
            self.db.execute(
                "INSERT INTO tenders (fingerprint,title,organization,country,deadline,publication_date,"
                "eligibility,category,submission_url,documents,summary,qualification,qualification_reason,"
                "status,discovered_at,query) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (t.fingerprint, t.title, t.organization, t.country,
                 t.deadline.isoformat() if t.deadline else None,
                 t.publication_date.isoformat() if t.publication_date else None,
                 t.eligibility, t.category, t.submission_url, json.dumps(t.documents), t.summary,
                 t.qualification, t.qualification_reason, t.status.value, t.discovered_at, t.query))
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def search(self, country: str | None = None, status: str | None = None, category: str | None = None,
               text: str | None = None, include_expired: bool = False, today: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM tenders WHERE 1=1", []
        for col, val in (("country", country), ("status", status), ("category", category)):
            if val:
                sql += f" AND {col}=?"
                args.append(val)
        if text:
            sql += " AND (title LIKE ? OR organization LIKE ? OR summary LIKE ?)"
            args += [f"%{text}%"] * 3
        if not include_expired and today:
            sql += " AND (deadline IS NULL OR deadline >= ?)"
            args.append(today)
        sql += " ORDER BY (deadline IS NULL), deadline, id DESC"
        rows = [dict(r) for r in self.db.execute(sql, args)]
        for r in rows:
            r["documents"] = json.loads(r["documents"] or "[]")
        return rows

    def set_status(self, tender_id: int, status: Status) -> None:
        self.db.execute("UPDATE tenders SET status=? WHERE id=?", (status.value, tender_id))
        self.db.commit()

    def pending_alerts(self) -> list[dict]:
        """New tenders the user has not acknowledged yet (Egypt first)."""
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM tenders WHERE alerted=0 ORDER BY (country='Egypt') DESC, id DESC")]
        for r in rows:
            r["documents"] = json.loads(r["documents"] or "[]")
        return rows

    def acknowledge_alerts(self) -> None:
        self.db.execute("UPDATE tenders SET alerted=1 WHERE alerted=0")
        self.db.commit()
