"""Read Agent 3's earlier curricula from its checkpoint database, so Agent 4 can use any of them,
not only the one generated in the current browser session.

Agent 3 saves every curriculum under its own thread_id in the same SQLite file the graph uses.
We only READ it, and we do not call Agent 3's service (that would need GROQ/TAVILY keys)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .adapters import course_from_agent3
from .schemas import CourseInfo


@dataclass(frozen=True)
class Agent3Record:
    thread_id: str
    title: str
    status: str            # approved | in_review | draft
    saved_at: str          # ISO timestamp of the latest checkpoint
    curriculum: object     # src.agent3.schemas.Curriculum
    level: str
    industry: str | None
    country: str | None
    framework: str | None

    @property
    def label(self) -> str:
        return f"{self.title}  |  {self.status}  |  {self.saved_at[:16].replace('T', ' ')}"

    def to_course(self) -> CourseInfo:
        return course_from_agent3(self.curriculum, level=self.level, industry=self.industry,
                                  country=self.country, framework=self.framework)


def list_agent3_history(db_path: Path | None = None, limit: int = 30) -> list[Agent3Record]:
    """Newest first. Threads without a curriculum (failed runs) are skipped. Never raises for a
    missing/unreadable database: an empty list means 'nothing to offer'."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    from src.agent3 import config as a3_config
    from src.agent3.schemas import Curriculum

    path = Path(db_path or a3_config.CHECKPOINT_DB)
    if not path.exists():
        return []
    conn = sqlite3.connect(path, check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        rows = conn.execute("SELECT thread_id FROM checkpoints GROUP BY thread_id "
                            "ORDER BY MAX(checkpoint_id) DESC LIMIT ?", (limit,)).fetchall()
        records: list[Agent3Record] = []
        for (thread_id,) in rows:
            tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
            values = (tup.checkpoint.get("channel_values") or {}) if tup else {}
            if not values.get("curriculum"):
                continue
            paused = any(w[1] == "__interrupt__" for w in (tup.pending_writes or []))
            status = "approved" if values.get("status") == "approved" else ("in_review" if paused else "draft")
            req = values.get("request") or {}
            records.append(Agent3Record(
                thread_id=thread_id, title=values["curriculum"].get("title", "(untitled)"), status=status,
                saved_at=str(tup.checkpoint.get("ts", "")), curriculum=Curriculum.model_validate(values["curriculum"]),
                level=req.get("skill_level", "Not specified"), industry=req.get("industry"),
                country=req.get("country"), framework=req.get("framework")))
        return records
    except sqlite3.Error:
        return []
    finally:
        conn.close()
