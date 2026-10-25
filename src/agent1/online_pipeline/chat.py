"""The REX Assistant in the terminal.

Run from the repo root:  python -m src.agent1.online_pipeline.chat
Commands while chatting:  /debug  show or hide what was searched,  /quit (or /end, /exit)  leave.

Each turn: understand the message -> search the vector store -> write the reply from what was found.
"""
import sys

from ..offline_indexing.store import STORE_DIR
from .answer import answer
from .retrieval import Retrieval, catalogue, format_catalogue, hidden_by_limits, known_values, retrieve
from .understand import understand

GREETING = "Hello, I'm REX from Andalusia Academy. Tell me what you'd like to learn.\nمرحباً، أنا REX من أكاديمية أندلسية. أخبرني ماذا تريد أن تتعلم."


def respond(history: list[dict], message: str, embed, llm, options: dict, store_dir=STORE_DIR, profile=None):
    """Add the lead's message to the history, add the reply to it, and return (reply, plan, retrieval).
    `profile` is the optional LeadProfile from the intake questions; what the lead says in the chat wins over it."""
    history.append({"role": "user", "content": message})
    plan = understand(history, llm, options, profile)
    courses = catalogue(store_dir)
    if plan.get("list_all"):   # "show me everything": the search cap of 3 courses cannot answer that
        retrieval = Retrieval(hits=[], catalogue=format_catalogue(courses))
    else:
        own = profile.constraints() if profile else {}
        constraints = {**own, **plan["constraints"]}
        retrieval = retrieve(plan["search_query"], embed, constraints, store_dir=store_dir)
        if own:   # the intake limits hide courses silently, so find out what they hid for this question
            retrieval.note = hidden_by_limits(plan["search_query"], embed, constraints, retrieval.courses, store_dir)
    retrieval.total_courses = len(courses)
    reply = answer(history, retrieval, llm, profile)
    history.append({"role": "assistant", "content": reply})
    return reply, plan, retrieval


def main() -> None:
    from ..offline_indexing.embed import sentence_transformer_embedder
    from .llm import groq_llm

    print("Loading...")
    embed, llm = sentence_transformer_embedder(), groq_llm()
    options = {"departments": known_values("department"), "levels": known_values("skill_level")}
    history, debug = [], False
    profile = None
    if sys.stdin.isatty():   # the intake questions need a person at the keyboard; piped input skips them
        from .profile import ask_profile
        profile = ask_profile(options["levels"])
        if not profile.is_empty():
            print(f"[noted: {profile.describe()}]")
    print(f"\n{GREETING}\n(/debug to see the search, /quit to leave)\n")
    pending = profile.intro_message() if profile else ""   # answered the questions: suggest courses right away
    while True:
        if pending:
            message, pending = pending, ""
            print(f"You: {message}")
        else:
            try:
                message = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not message:
                continue
            if not sys.stdin.isatty():
                print(message)  # input came from a pipe or file, so show it as if it had been typed
        if message in ("/quit", "/end", "/exit"):
            break
        if message == "/debug":
            debug = not debug
            print(f"[debug {'on' if debug else 'off'}]")
            continue
        try:
            reply, plan, retrieval = respond(history, message, embed, llm, options, profile=profile)
        except Exception as error:  # a network or rate-limit problem should not end the chat
            if history and history[-1]["role"] == "user":
                history.pop()  # forget the message that failed, so the lead can resend it
            print(f"REX: Sorry, something went wrong. Please try again.\n[{type(error).__name__}: {str(error)[:400]}]\n")
            continue
        if debug:
            print(f"[search: {plan['search_query']!r} | filters: {retrieval.applied} | courses: {retrieval.courses}]")
            print(f"[chunks: {', '.join(h['chunk_id'] for h in retrieval.hits)}]")
        print(f"REX: {reply}\n")


if __name__ == "__main__":
    main()
