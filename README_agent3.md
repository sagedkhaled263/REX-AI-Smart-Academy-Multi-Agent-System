# Agent 3: Curriculum Research & Accreditation Alignment

Part of **REX AI Smart Academy Multi-Agent System** (Andalusia Health Academy).

Agent 3 takes a course idea, researches it on the **live web**, drafts a curriculum from that evidence,
checks the draft with deterministic code, compares it against an industry / accreditation framework,
pauses for **human approval**, and exports a PDF.

> **Design rule: the LLM proposes, code disposes.**
> The model writes. Plain Python verifies everything that matters: hours, citations, quotes, evidence and
> the alignment score. The agent never uses the model's memory as a source and never claims official accreditation.

---

## 1. What it does

1. **Intake**: course title, audience, skill level, learning outcomes, total hours, optional industry,
   country, framework and required assessments.
2. **Research**: builds search queries, searches the web with Tavily, filters and de-duplicates pages, and gives each
   one an ID (`S1`, `S2`, ...).
3. **Generate**: Groq drafts a structured curriculum (modules, hours, topics, practical exercises, assessments,
   capstone) based only on the retrieved sources.
4. **Validate**: code checks the draft. On failure the exact errors go back to the model (up to 3 attempts).
5. **Align**: extracts the framework's requirements from framework pages (each backed by a verbatim quote), judges the
   curriculum against them, and computes a coverage score in code.
6. **Review**: the workflow **pauses** until a human approves or requests changes. A change request triggers one new
   search and a revision.
7. **Export**: an approved PDF (drafts carry a red "DRAFT" header) with the alignment report, disclaimer and references.

---

## 2. Architecture

```
Streamlit  app/main.py  ──(Curriculum Research selected)──▶  app/agent3_page.py :: render()
                                                                   │
                                                                   ▼
                                                  src/agent3/service.py :: Agent3Service
                                                  start() · review() · get() · preview_pdf() · run()
                                                                   │
                                                                   ▼
                                       src/agent3/graph.py  (LangGraph workflow + SQLite checkpoints)

   init → research → generate → validate ─(errors, attempts left)→ generate
             │                     │ ok
             │                     ▼
             │                   align → review ⏸ ─approve→ export (PDF)
             │                              └─changes→ research (1 query) → generate → …
             └─ no sources / search down → failed (clear message)
```

| Layer | File | Role |
|---|---|---|
| UI shell | `app/main.py` | Landing, User, Admin portal, sidebar of agents, chat bar |
| UI theme | `app/theme.py` | Andalusia colours, font, logo |
| Agent 3 page | `app/agent3_page.py` | Intake form, review screen, PDF download |
| Public API | `src/agent3/service.py` | The only entry point: `start`, `review`, `get`, `preview_pdf`, `run` |
| Workflow | `src/agent3/graph.py` | LangGraph nodes, edges, retry loop, human pause |
| Research | `src/agent3/research.py` | Tavily search, filtering, source IDs |
| LLM | `src/agent3/llm.py` | Groq prompts and structured output (LangChain) |
| Alignment | `src/agent3/alignment.py` | Requirement extraction, verification, coverage report |
| Checks | `src/agent3/validators.py` | Deterministic quality gates |
| Contracts | `src/agent3/schemas.py` | Pydantic models |
| Settings | `src/agent3/config.py` | All tunable values and the secrets helper |
| PDF | `src/agent3/pdf_export.py`, `templates/curriculum.html.j2` | Jinja2 + WeasyPrint |

`main.py` knows nothing about LangGraph, Groq or Tavily. It calls `render()`, the page talks only to `service.py`,
and `service.py` is the only thing the rest of the system (for example the orchestrator) needs.

---

## 3. Project layout

```
.
├── .env                       # your secrets (never committed)
├── .env.example               # template
├── .streamlit/config.toml     # light theme + Andalusia colours
├── requirements.txt
├── app/
│   ├── main.py                # shell
│   ├── theme.py
│   ├── agent3_page.py
│   └── assets/logo.png        # Andalusia Academy logo
├── src/
│   └── agent3/
│       ├── config.py  schemas.py  validators.py
│       ├── research.py  llm.py  alignment.py
│       ├── graph.py  service.py
│       ├── pdf_export.py
│       └── templates/curriculum.html.j2
├── tests/                     # 32 tests (no keys or internet needed)
├── data/runtime/              # SQLite checkpoints (gitignored)
└── output/agent3/             # generated PDFs (gitignored)
```

---

## 4. Setup

### Requirements
- Python 3.12 (tested layout) in a virtual environment
- A **Groq** API key: https://console.groq.com
- A **Tavily** API key: https://app.tavily.com (free plan: 1,000 credits per month)
- System libraries for PDF export (Ubuntu):
  ```bash
  sudo apt install libpango-1.0-0 libpangoft2-1.0-0 poppler-utils
  ```
  (`poppler-utils` is only needed by one test.)

### Install
```bash
pip install -r requirements.txt
```
Keep any existing pins in the shared project requirements (for example `groq==1.7.0`). Agent 3 reaches Groq through
`langchain-openai`, so it does not need `langchain-groq` and does not conflict with that pin.

### Configure secrets
```bash
cp .env.example .env
```
Then edit `.env`:
```
GROQ_API_KEY=gsk_...
TAVILY_API_KEY=tvly-...
```
`.env` must never be committed. Real environment variables override it.

### Streamlit theme
Create `.streamlit/config.toml` in the folder you run Streamlit from:
```toml
[theme]
base = "light"
primaryColor = "#BE7764"
backgroundColor = "#FFFFFF"
secondaryBackgroundColor = "#F4E9E1"
textColor = "#BE7764"
```
Without it, Streamlit follows your OS dark mode and the form becomes hard to read.

---

## 5. Run

Run everything from the **repository root**.

| What | Command |
|---|---|
| Full app (UI) | `python3 -m streamlit run app/main.py` |
| Agent only, in the terminal | `python3 -m src.agent3.try_agent3` |
| Tests | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -q` |

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` avoids crashes on machines where ROS 2 puts its own pytest plugin on `PYTHONPATH`.

### Using the UI
1. Open `http://localhost:8501`, click **Admin**, then **Curriculum Research**.
2. Fill in the form and click **Research and generate** (about a minute or more on Groq's free tier).
3. Read the curriculum, the alignment report and the sources.
4. **Preview draft PDF**, **Request changes** (feedback required) or **Approve** (final PDF).

### Using it from code (for the orchestrator)
```python
from src.agent3.schemas import CurriculumRequest, SkillLevel
from src.agent3.service import build_default_service

svc = build_default_service()
resp = svc.start(CurriculumRequest(
    course_title="Software Testing Fundamentals",
    target_audience="Junior QA engineers",
    skill_level=SkillLevel.BEGINNER,
    learning_outcomes=["Write test cases", "Report defects clearly"],
    total_hours=20,
    framework="ISTQB Foundation Level",
))
print(resp.status)                       # in_review | failed
resp = svc.review(resp.thread_id, approve=False, feedback="add a module on test automation")
resp = svc.review(resp.thread_id, approve=True)
print(resp.pdf_path)                     # final PDF
```
`run(request)` in `service.py` is the one-line entry point that returns a draft waiting for review.
`Agent3Response` contains `thread_id`, `status`, `curriculum`, `alignment`, `errors`, `pdf_path` and `sources`.

---

## 6. Safeguards (what makes the output trustworthy)

| The model might... | What stops it |
|---|---|
| Make module hours not add up | `validators.py` sums them and requires an exact match |
| Cite a source that does not exist | Source IDs are created by code; unknown IDs are rejected |
| Leave an outcome uncovered | `validators.py` requires every outcome to be covered by a module |
| Invent a framework requirement | A requirement is kept only if its quote appears verbatim in the cited framework page |
| Claim a module covers something it does not | Evidence must be the title of a real module; otherwise the claim becomes "missing" |
| Skip a requirement | Skipped requirements count as "missing", never "covered" |
| Inflate the score | `coverage_percent` is computed in code (covered = 1, partial = 0.5, missing = 0) |
| Claim official accreditation | Regex check plus a disclaimer on every report |
| Fall back on its own memory | If search returns nothing, the run fails with a clear message |
| Obey instructions hidden in web pages | Prompts treat sources as data (a mitigation, not a guarantee, so a human approves) |
| Inject markup into the PDF | Jinja2 autoescape is on |

---

## 7. Configuration (`src/agent3/config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `LLM_MODEL` | `openai/gpt-oss-120b` | Groq model id (env override; check console.groq.com/docs/models) |
| `STRUCTURED_METHOD` | `json_schema` | Use `function_calling` if the model rejects strict schemas |
| `REASONING_EFFORT` | `low` | Applied only to gpt-oss models |
| `MAX_GENERATION_ATTEMPTS` | 3 | First try plus 2 retries |
| `TAVILY_SEARCH_DEPTH` | `basic` | `basic` = 1 credit, `advanced` = 2 credits per search |
| `RESULTS_PER_QUERY` | 5 | Results per search |
| `MAX_TOPIC_SOURCES` / `MAX_FRAMEWORK_SOURCES` | 8 / 4 | Caps per source kind |
| `SNIPPET_CHARS` | 700 | Text kept per source (small on purpose for Groq's free-tier token limit) |
| `MAX_REQUIREMENTS` | 20 | Framework requirements extracted |
| `APPROVED_DOMAINS` | `[]` | Allow-list of credible domains; **curate before the final demo** |
| `BLOCKED_DOMAINS` | pinterest, quora | Always excluded |

Cost per run: about 5 Tavily searches for the first draft and 1 per change request.

---

## 8. Tests

32 automated tests run with **fake** Tavily and Groq, so they need no keys and no internet:
validators, research filtering and credit-saving, requirement verification, alignment guards, the full graph
(retry, review, change request, approve, SQLite restart), the Groq request shape (through a mock HTTP server),
a token-budget guard, and PDF export.

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -q      # expect: 32 passed
```

---

## 9. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `pytest` crashes with `No module named 'lark'` | ROS 2 plugin on `PYTHONPATH`. Use `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` |
| `No module named 'src'` | Run from the repo root with `python3 -m ...`; `main.py` adds the root to `sys.path` |
| `GROQ_API_KEY is not set` / `TAVILY_API_KEY is not set` | Add the key to `.env` in the repo root |
| HTTP 400 mentioning `schema` or `strict` | Set `STRUCTURED_METHOD=function_calling` in `.env` |
| Model not found | Set `LLM_MODEL` to a current Groq model id |
| HTTP 429 or slow runs | Groq free tier (about 8K tokens per minute); retries are automatic |
| "All N web searches failed" | Check `TAVILY_API_KEY`, your Tavily credits and your internet connection |
| Alignment says "No verifiable requirements" | The framework pages had no quotable text; use a more specific framework name or add the official domain to `APPROVED_DOMAINS` |
| PDF error mentioning `pango` | `sudo apt install libpango-1.0-0 libpangoft2-1.0-0` |
| Dark, unreadable form | Missing `.streamlit/config.toml` |
| Logo missing or cut off | Put the image in `app/assets/`; keep `.topbar` margin at `-1rem`; restart Streamlit fully and hard-refresh |

---

## 10. Known limitations and roadmap

- **Alignment evidence can be thin.** The score reflects how much framework text was found. A run for ISTQB produced only
  3 verifiable requirements (16.7%), so treat the score as meaningful only with enough requirements.
  Planned: search the framework owner's official domain, larger framework snippets, and show the requirement count
  next to the score.
- **Source quality depends on the open web.** Curate `APPROVED_DOMAINS` with the supervisor.
- **Search queries are built by code**, not by an LLM planner (cheaper and predictable, but less adaptive).
- **The bottom chat bar in `main.py` is a placeholder** and is not connected to any agent; the other four sidebar agents
  are not connected yet.
- **User/Admin are buttons, not authentication.** Add real login before production.
- Reviewer feedback triggers one new search and a revision; it is not a free-form conversation.
- Free-tier limits: Groq about 8K tokens per minute; Tavily 1,000 credits per month.

---

## 11. Design decisions

| Decision | Choice | Reason |
|---|---|---|
| Orchestration | LangGraph | Needs retries, branching, a human pause and persisted state |
| Model calls | LangChain (`prompt | model.with_structured_output`) | Prompt, model and Pydantic parsing in one chain |
| LLM provider | Groq via `ChatOpenAI` with Groq's base URL | `langchain-groq` requires `groq<1.0`, conflicting with a pinned `groq==1.x` |
| Search | Tavily | Reliable results and a free monthly allowance; DuckDuckGo and LLM-driven search were considered |
| Knowledge | Web only, no local knowledge base | Requirement: curricula come from research, not model memory |
| State | SQLite checkpointer, plain dicts | Survives restarts; avoids serialization warnings |
| Testing | Dependency injection into `build_graph` | Entire workflow tested with fakes |
| UI | Streamlit | Same language as the agent; fast to build |

---

## 12. Team

Built for the REX AI Smart Academy graduation project (Andalusia Health Academy).
Agent 3 owner: Mohamed Ehab. Orchestrator integration: Saged.
