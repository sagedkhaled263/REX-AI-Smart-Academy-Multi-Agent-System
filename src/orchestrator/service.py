"""Public interface of the orchestrator: what the Streamlit page calls (and the one entry point to all five agents).

    service = build_default_service()
    reply = service.handle(session_id, "admin", "create a curriculum for Medical Coding")
    reply.text, reply.artifacts, reply.waiting, reply.in_flow
"""
from __future__ import annotations

from .actions import Actions
from .agents import Agents, build_default_agents
from .drivers import build_drivers
from .graph import build_graph
from .router import Classify, make_classifier, make_llm_classifier
from .schemas import JobInfo, Reply
from .session import Sessions


class OrchestratorService:
    def __init__(self, agents: Agents, classify: Classify | None = None):
        self.agents = agents
        self.sessions = Sessions()
        self.actions = Actions(agents, build_drivers(agents))
        self.graph = build_graph(self.actions, classify or make_classifier())

    def handle(self, session_id: str | None, role: str, message: str) -> Reply:
        """One message in, one reply out. `role` is "admin" or "lead"; anything else is treated as a lead."""
        role = role if role == "admin" else "lead"
        session, created = self.sessions.get(session_id, role)
        text = (message or "").strip()
        if not text:
            return self.actions.reply(session, "Please type a message.")
        with self.sessions.lock_for(session.id):
            if created and role == "admin":
                self.actions.rehydrate(session)
            state = self.graph.invoke({"session": session, "role": role, "message": text})
            reply = state["reply"]
            session.recent = (session.recent + [("admin", text), ("assistant", reply.text)])[-6:]
            return reply

    def waiting(self, session_id: str) -> list[JobInfo]:
        session, _ = self.sessions.get(session_id)
        return list(session.jobs)

    def reset(self, session_id: str) -> None:
        self.sessions.drop(session_id)


def build_default_service() -> OrchestratorService:
    """Real agents (each built on first use) and the model router, with the keyword rules as a safety net."""
    classifier = None
    try:
        from .llm import make_router_llm
        classifier = make_llm_classifier(make_router_llm())
    except Exception:                       # no GROQ_API_KEY: keyword routing still works
        pass
    return OrchestratorService(build_default_agents(), make_classifier(classifier))
