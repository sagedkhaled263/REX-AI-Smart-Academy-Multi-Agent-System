"""Conversational intake. Asks structured questions one at a time, validates every answer in code, and
finally builds the same request objects the forms build. No LLM is involved: the questions are scripted,
so the chat is fast, free, predictable and easy to test.

The engine knows nothing about Streamlit or about any particular agent. It works on a `State` object
and returns the assistant's messages as plain Markdown strings."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_YES = {"yes", "y", "ok", "okay", "go", "generate", "confirm", "start", "نعم", "ايوه", "أيوه", "تمام"}
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+\s*[.)])\s*")

Parser = Callable[[str], Any]      # text -> value; raises ValueError("friendly message") for a bad answer


# ------------------------------------------------------------------ answer parsers
def text(min_len: int = 1, max_len: int = 300) -> Parser:
    def parse(raw: str) -> str:
        value = raw.strip()
        if len(value) < min_len:
            raise ValueError(f"Please write at least {min_len} characters.")
        if len(value) > max_len:
            raise ValueError(f"That is too long ({len(value)} characters). The limit is {max_len}.")
        return value
    return parse


def integer(lo: int, hi: int) -> Parser:
    def parse(raw: str) -> int:
        numbers = re.findall(r"\d+", raw.translate(_DIGITS))
        if len(numbers) != 1:
            raise ValueError(f"Please send one whole number between {lo} and {hi}, for example {lo}.")
        value = int(numbers[0])
        if not lo <= value <= hi:
            raise ValueError(f"Please choose a number between {lo} and {hi}.")
        return value
    return parse


def choice(options: list[tuple[str, str]]) -> Parser:
    """options: (value, label). Accepts the number, the exact label or value, or a part of the label
    that matches exactly one option."""
    def parse(raw: str) -> str:
        said = raw.strip().casefold()
        digits = said.translate(_DIGITS)
        if digits.isdigit() and 1 <= int(digits) <= len(options):
            return options[int(digits) - 1][0]
        for value, label in options:
            if said in (value.casefold(), label.casefold()):
                return value
        partial = [value for value, label in options if said and said in label.casefold()]
        if len(partial) == 1:
            return partial[0]
        raise ValueError("Please pick one option by its number, for example 1.")
    return parse


def item(max_len: int = 300) -> Parser:
    """One entry of a list question (a learning outcome, for example)."""
    return text(3, max_len)


# ------------------------------------------------------------------ questions and state
def _always(_: dict) -> bool:
    return True


def _show(value: Any) -> str:
    if value is None or value == [] or value == "":
        return "-"
    if isinstance(value, list):
        return "; ".join(str(v) for v in value)
    return str(value)


@dataclass(frozen=True)
class Question:
    key: str                          # name of the answer (the field it fills)
    label: str                        # short name used in the summary
    prompt: str                       # what the assistant asks
    parse: Parser
    kind: str = "single"              # "single" or "list" (several messages, finished with "done")
    optional: bool = False            # the user may answer "skip"
    min_items: int = 1                # list questions only
    hint: str = ""                    # an example, shown under the question
    options: tuple[tuple[str, str], ...] = ()   # (value, label): shown as a numbered list
    when: Callable[[dict], bool] = _always      # a question can depend on earlier answers
    show: Callable[[Any], str] = _show          # how the answer appears in the summary


@dataclass
class State:
    answers: dict = field(default_factory=dict)
    buffer: list = field(default_factory=list)       # items collected so far for the current list question
    phase: str = "asking"                            # asking | confirm | done
    result: Any = None                               # the built request object once phase == "done"
    undo: tuple | None = None                        # (key, old value) while a changed answer is being re-asked


COMMANDS_HELP = ("Commands: **back** (previous question), **skip** (optional questions), "
                 "**restart** (start again), **help**.")


class Intake:
    def __init__(self, title: str, questions: list[Question], build: Callable[[dict], Any], intro: str = ""):
        keys = [q.key for q in questions]
        if len(set(keys)) != len(keys):
            raise ValueError("Question keys must be unique.")
        self.title, self.questions, self._build, self.intro = title, questions, build, intro

    # ---- helpers
    def applicable(self, state: State) -> list[Question]:
        return [q for q in self.questions if q.when(state.answers)]

    def current(self, state: State) -> Question | None:
        """The first applicable question that has no answer yet (None = everything is answered)."""
        return next((q for q in self.applicable(state) if q.key not in state.answers), None)

    def progress(self, state: State) -> tuple[int, int]:
        applicable = self.applicable(state)
        return sum(1 for q in applicable if q.key in state.answers), len(applicable)

    def format_question(self, q: Question) -> str:
        lines = [f"**{q.prompt}**"]
        if q.options:
            lines += [f"{i}. {label}" for i, (_, label) in enumerate(q.options, 1)]
        if q.hint:
            lines.append(f"_{q.hint}_")
        if q.kind == "list":
            lines.append("_Send one item per message (or one per line). Type **done** when you have finished._")
        if q.optional:
            lines.append("_Optional: type **skip** to leave it empty._")
        return "\n\n".join(lines) if q.options else "\n".join(lines)

    def _ask(self, state: State) -> list[str]:
        q = self.current(state)
        if q is not None:
            return [self.format_question(q)]
        state.phase = "confirm"
        return [self._summary(state)]

    def _summary(self, state: State) -> str:
        rows = [f"{i}. **{q.label}:** {q.show(state.answers.get(q.key))}"
                for i, q in enumerate(self.applicable(state), 1)]
        return ("Here is what I understood:\n\n" + "\n".join(rows) +
                "\n\nReply **yes** to start, **change 2** (a row number) to edit an answer, or **restart**.")

    # ---- conversation
    def start(self) -> tuple[State, list[str]]:
        state = State()
        first = [self.intro] if self.intro else []
        return state, first + self._ask(state)

    def reply(self, state: State, raw: str) -> list[str]:
        """Handle one user message. Mutates `state` and returns the assistant's messages."""
        said = (raw or "").strip()
        command = said.casefold()
        if not said:
            return ["Please type an answer."]
        if state.phase == "done":
            return ["Your request was already submitted. Use **restart** or the mode buttons to begin a new one."]
        if command in {"restart", "start over"}:
            state.answers.clear(); state.buffer.clear(); state.undo = None; state.phase = "asking"
            return ["Okay, starting again."] + self._ask(state)
        if command in {"help", "?"}:
            q = self.current(state)
            return [COMMANDS_HELP + ("\n\n" + self.format_question(q) if q else "")]
        if state.phase == "confirm":
            return self._reply_confirm(state, command)
        if command == "back":
            return self._back(state)
        if command == "cancel" and state.undo:
            key, old = state.undo
            state.answers[key], state.undo, state.buffer = old, None, []
            return ["Kept your earlier answer."] + self._ask(state)
        return self._reply_question(state, said, command)

    def _reply_question(self, state: State, said: str, command: str) -> list[str]:
        q = self.current(state)
        if q is None:
            return self._ask(state)
        if command == "skip":
            if not q.optional:
                return ["This question is required. " + COMMANDS_HELP]
            state.answers[q.key] = [] if q.kind == "list" else None
            state.undo = None
            return self._ask(state)
        if q.kind == "list":
            return self._reply_list(state, q, said, command)
        try:
            value = q.parse(said)
        except ValueError as exc:
            return [f"{exc}"]
        state.answers[q.key], state.undo = value, None
        return self._ask(state)

    def _reply_list(self, state: State, q: Question, said: str, command: str) -> list[str]:
        if command == "done":
            if len(state.buffer) < q.min_items:
                return [f"I need at least {q.min_items} item(s) before you finish. Send the first one."]
            state.answers[q.key], state.buffer, state.undo = list(state.buffer), [], None
            return self._ask(state)
        added, problems = [], []
        for line in said.splitlines():
            line = _BULLET.sub("", line).strip()
            if not line:
                continue
            try:
                added.append(q.parse(line))
            except ValueError as exc:
                problems.append(f"'{line[:40]}': {exc}")
        state.buffer.extend(added)
        if problems and not added:
            return problems
        note = f"Added {len(added)} (total {len(state.buffer)}). Send another, or type **done**."
        return [note + ("\n\nNot added: " + "; ".join(problems) if problems else "")]

    def _back(self, state: State) -> list[str]:
        if state.buffer:
            removed = state.buffer.pop()
            return [f"Removed the last item ('{removed[:40]}'). Send another, or type **done**."]
        answered = [q for q in self.applicable(state) if q.key in state.answers]
        if not answered:
            return ["This is the first question."]
        state.answers.pop(answered[-1].key)
        state.undo = None
        return self._ask(state)

    def _reply_confirm(self, state: State, command: str) -> list[str]:
        if command in _YES:
            try:
                state.result = self._build(dict(state.answers))
            except Exception as exc:                      # a pydantic ValidationError, usually
                return [f"I cannot submit this yet: {_first_problem(exc)}\n\nUse **change N** to fix it."]
            state.phase = "done"
            return ["Great. Starting now."]
        match = re.fullmatch(r"(?:change|edit)\s+(\d+)", command.translate(_DIGITS))
        rows = self.applicable(state)
        if match and 1 <= int(match.group(1)) <= len(rows):
            q = rows[int(match.group(1)) - 1]
            state.undo = (q.key, state.answers.pop(q.key, None))
            state.phase = "asking"
            return [self.format_question(q) + "\n\n_Type **cancel** to keep the old answer._"]
        return ["Reply **yes** to start, **change N** to edit row N, or **restart**."]


def _first_problem(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return f"{where}: {first.get('msg', 'invalid value')}"
    return str(exc)