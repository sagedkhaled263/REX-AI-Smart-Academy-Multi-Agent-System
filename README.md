# REX AI – Smart Academy Multi-Agent System

AI graduation project for **Andalusia Academy**. REX AI is a multi-agent system that automates the academy's core work:
answering leads, finding tenders, designing curricula, writing documents and running marketing. The agents have clear
responsibilities, pass data to each other, and are driven from one chat by an **Orchestrator**.

> Nothing is approved, sent or published without a human saying so, and every agent works only from approved or sourced data.

## The agents

| # | Agent | What it does | Main tech |
|---|-------|--------------|-----------|
| 1 | **REX Assistant** | Arabic/English chatbot that recommends courses and answers questions from the academy's own data (RAG) | LangGraph, ChromaDB, multilingual-e5 embeddings, Groq |
| 2 | **RFP & Tender Research** | Finds education/training tenders in **Egypt and Saudi Arabia only**, extracts the details, filters, de-duplicates, stores and alerts | LangGraph, Tavily search, Groq structured output, SMTP |
| 3 | **Curriculum & Accreditation** | Researches and designs a curriculum, checks alignment with a standard, exports a PDF after review | LangGraph, Tavily, Groq, WeasyPrint |
| 4 | **Educational Content** | Writes documents (guides, proposals, question banks ...) from an approved curriculum, exports PDF, optional email | LangGraph, Groq, Jinja2, WeasyPrint |
| 5 | **AI Marketing** | Writes a campaign (LinkedIn, ads, email, WhatsApp ...) from an approved curriculum; manual approval | LangGraph, Groq |
| - | **Orchestrator** | One chat for the admin: understands the message, picks the agent(s), asks only what is missing | LangGraph, Groq router model |
| - | **Admin login** | `@andalusia.net` email + PIN | PBKDF2 hashed PINs, CSV file |

Agent details: [REX Assistant](docs/agent1.md) | [Curriculum](README_agent3.md) | [Orchestrator](docs/orchestrator.md).

## How they connect

```mermaid
flowchart TD
    UI["Streamlit app<br/>(lead chat | admin portal)"] --> ORCH["Orchestrator / Router"]
    ORCH --> A1[Agent 1: REX Assistant]
    ORCH --> A2[Agent 2: Tender Research]
    ORCH --> A3[Agent 3: Curriculum]
    ORCH --> A4[Agent 4: Documents]
    ORCH --> A5[Agent 5: Marketing]
    A3 -- approved curriculum --> A4
    A3 -- approved curriculum --> A5
```

- A **lead** (public chat) can only ever reach Agent 1.
- An **admin** talks to the Orchestrator, or opens a page per agent. The router model suggests the intent; code validates it,
  and keyword rules take over if there is no model.
- Details already in the message ("a LinkedIn campaign for students") are never asked again. One message can ask for several
  things ("a curriculum, a campaign and a document") and they run in order, each waiting for approval.
- Example workflow: `Curriculum created -> approved -> Marketing campaign -> admin reviews -> approved`.

## Key rules

- Agents use approved data and never invent course details.
- The tender agent returns only Egypt and Saudi Arabia.
- A course is never called accredited without evidence.
- Marketing content and documents need manual approval; the agents' own checks can refuse an approval (for example a campaign that says "free" without a real offer).
- Lead information is saved only with consent.

## Setup

Requires **Python 3.10+** (developed on 3.12).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # installs the CPU build of PyTorch
cp .env.example .env                     # then fill in the keys below
```

| Variable | Needed for |
|---|---|
| `GROQ_API_KEY` | all language-model steps ([console.groq.com](https://console.groq.com/keys)) |
| `TAVILY_API_KEY` | Agents 2 and 3 web search ([app.tavily.com](https://app.tavily.com)) |
| `SMTP_*` | optional emails (Agent 2 alerts, Agent 4 documents) |
| `LLM_MODEL`, `ROUTER_MODEL`, `REASONING_EFFORT` | optional model settings |

A missing key disables only the agent that needs it; the others keep working. Without `GROQ_API_KEY` the Orchestrator still
routes with its keyword rules.

### Build Agent 1's knowledge base (first run, and whenever the data changes)

```bash
python -m src.agent1.offline_indexing.ingest --apply   # catalog -> data/JSON files
python -m src.agent1.offline_indexing.build            # clean + chunk -> data/processed/
python -m src.agent1.offline_indexing.store            # embed the chunks -> data/vectorstore/ (first run downloads ~470 MB)
python -m src.agent1.online_pipeline.chat              # optional: try Agent 1 in the terminal
```

### Create an admin account

Admin accounts live in `data/admins.csv` (git-ignored). There is no default account; create yours:

```bash
python -m src.auth add you@andalusia.net "Your Name"   # asks for a 6-12 digit PIN (hidden); run again to reset it
python -m src.auth list                                # shows who can sign in, never the PINs
```

Five wrong PINs lock that email for five minutes.

## Run

```bash
streamlit run app/main.py
```

Choose **User** (lead chat with Agent 1) or **Admin** (sign in, then Orchestrator, REX Assistant, Tender Research,
Educational Content, Curriculum Research, AI Marketing). Agent 2 also runs from the terminal: `python -m src.agent2 --help`.

## Tests

```bash
python -m pytest -q
python -m pytest tests/orchestrator -q     # one area
```

Tests use fake models, search and PDF export, so they need no keys or network.

## Repository layout

```
app/            Streamlit app: main.py, login.py, one page per agent, orchestrator_page.py
src/agent1/     REX Assistant (offline_indexing/ + online_pipeline/)
src/agent2/     Tender research (search -> prefilter -> extract -> judge -> notify)
src/agent3/     Curriculum research and alignment
src/agent4/     Document generation and templates
src/agent5/     Marketing campaigns
src/orchestrator/  router, graph, actions, drivers, sessions
src/intake/     shared question-and-answer engine used by Agents 3, 4, 5
src/auth/       admin accounts and login checks
data/           course catalog (JSON, CSV, sources), processed chunks, runtime databases
docs/           orchestrator.md, agent1.md
tests/          one folder per area
```

## Team

Andalusia Academy graduation project. Branches: `main`, `saged`, `mohamed`.
