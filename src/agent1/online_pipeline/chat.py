"""The REX Assistant in the terminal.

Run from the repo root:  python -m src.agent1.online_pipeline.chat
Commands while chatting:  /debug  show or hide what was searched,  /quit (or /end, /exit)  leave.

Each turn: understand the message -> search the vector store -> write the reply from what was found.
"""
import sys

from ..offline_indexing.store import STORE_DIR
from .answer import answer
from .retrieval import known_values, retrieve
from .understand import understand

GREETING = "Hello, I'm REX from Andalusia Academy. Tell me what you'd like to learn.\nمرحباً، أنا REX من أكاديمية أندلسية. أخبرني ماذا تريد أن تتعلم."


def respond(history: list[dict], message: str, embed, llm, options: dict, store_dir=STORE_DIR):
    """Add the lead's message to the history, add the reply to it, and return (reply, plan, retrieval)."""
    history.append({"role": "user", "content": message})
    plan = understand(history, llm, options)
    retrieval = retrieve(plan["search_query"], embed, plan["constraints"], store_dir=store_dir)
    reply = answer(history, retrieval, llm)
    history.append({"role": "assistant", "content": reply})
    return reply, plan, retrieval


def main() -> None:
    from ..offline_indexing.embed import sentence_transformer_embedder
    from .llm import groq_llm

    print("Loading...")
    embed, llm = sentence_transformer_embedder(), groq_llm()
    options = {"departments": known_values("department"), "levels": known_values("skill_level")}
    history, debug = [], False
    print(f"\n{GREETING}\n(/debug to see the search, /quit to leave)\n")
    while True:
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
            reply, plan, retrieval = respond(history, message, embed, llm, options)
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
