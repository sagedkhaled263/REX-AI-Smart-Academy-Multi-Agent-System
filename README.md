# REX AI – Smart Academy Multi-Agent System

AI Graduation Project for **Andalusia Academy**.

## About the Project

REX AI is an AI-powered multi-agent system that helps the academy automate its core operations using specialized AI agents. It is more than a chatbot: it consists of agents with clearly defined responsibilities, data exchange between them, and coordinated workflows. Each agent completes a real task from start to finish.

The project is a functional prototype (MVP) covering course recommendation, tender discovery, curriculum design, document generation, and marketing.

## Current Status (Sprint 1)

| # | Agent | Status |
|---|-------|--------|
| 1 | **REX Assistant** | Working prototype in the terminal: Arabic and English chat that recommends courses from the academy's own data. See [REX Assistant: How It Works](#rex-assistant-how-it-works). Lead capture is not built yet. |
| 2 | RFP & Tender Research Agent | Not in this branch yet |
| 3 | Curriculum & Accreditation Agent | Not in this branch yet |
| 4 | Document Generation Agent | Not in this branch yet |
| 5 | Marketing Agent | Not in this branch yet |

Sprint 1 work in this repository: the initial knowledge base (16 courses, instructors, prices and schedules) and the basic chatbot demonstration.

## Objectives

- Build an intelligent course recommendation assistant.
- Automate educational tender and RFP discovery.
- Support curriculum research and accreditation alignment.
- Generate professional educational documents and PDFs.
- Automate basic marketing content and campaigns.
- Integrate multiple AI agents into one accessible system.
- Ensure all generated outputs are traceable to appropriate source data.

## The Agents

| # | Agent | What it does |
|---|-------|--------------|
| 1 | **REX Assistant** | Course recommendation chatbot for potential students (leads) |
| 2 | **Educational RFP & Tender Research Agent** | Discovers education and training tenders in Egypt and Saudi Arabia |
| 3 | **Curriculum Research & Accreditation Alignment Agent** | Researches, designs, and evaluates training curricula |
| 4 | **Educational Content & Document Generation Agent** | Generates structured training documents as PDFs |
| 5 | **AI Marketing Agent** | Generates marketing campaigns and promotional content for courses |

### Agent 1 – REX Assistant
Helps leads choose the most suitable course. It communicates in Arabic or English, learns the lead's background, education level, experience, interests, and career goals, and asks follow-up questions before recommending. It recommends courses available at the academy and explains why each one fits. It answers questions about course content, duration, format, fees, offers, prerequisites, instructors, target audience, and career opportunities, using the academy's approved data rather than inventing details. With the user's consent, it captures basic lead information for follow-up.

### Agent 2 – Educational RFP & Tender Research Agent
Finds educational and training-related RFPs, RFQs, and tenders in **Egypt and Saudi Arabia only**; opportunities elsewhere are excluded. It searches public tender portals, government websites, and training organizations for opportunities in education and training, technical training, professional development, digital transformation, software and IT training, and corporate learning. For each opportunity it extracts the title, issuing organization, country, deadline, eligibility requirements, training category, submission link, publication date, and available documents. It filters unrelated and expired opportunities, detects duplicates, writes a short AI summary, assesses whether the academy may qualify, stores results in a searchable dashboard or Google Sheet, and sends alerts for newly found RFPs. Relevant Egyptian opportunities are flagged immediately for review; Saudi opportunities go into the monitored pipeline.

### Agent 3 – Curriculum Research & Accreditation Alignment Agent
Researches, designs, and evaluates training curricula based on course objectives, industry needs, and applicable accreditation requirements. It researches topics from approved, credible sources, analyzes educational and industry skill requirements, and generates a structured curriculum that defines objectives, target audience, prerequisites, learning outcomes, modules and topics, training hours, practical exercises, assessments, and a capstone project. It compares the curriculum against selected accreditation or competency standards, identifies missing topics or learning outcomes, and exports a professional PDF. Instructors or administrators can review and request changes before approval. It can propose alignment with accreditation requirements but never claims a course is officially accredited without supporting evidence.

### Agent 4 – Educational Content & Document Generation Agent
Generates structured training materials from approved templates and curriculum data. Supported document types: course description, course proposal, curriculum PDF, participant guide, facilitator/instructor guide, presentation outline or slides, question bank, assessment rubrics, capstone project brief, and learning outcomes and assessment plan. The user selects a document type, the agent retrieves the course information and generates the content from a template, the user reviews and edits it, and the result is exported to PDF (Arabic and English where applicable). Approved documents can be downloaded and optionally distributed by email.

### Agent 5 – AI Marketing Agent
Generates marketing campaigns and promotional content from approved course details and the intended target audience. It produces social media captions, Facebook/Instagram ad copy, LinkedIn posts, email content, WhatsApp promotional messages, campaign headlines, and calls to action, with multiple variations of each. It also recommends a simple campaign strategy. It connects with the Curriculum Agent to keep course information accurate, and nothing is sent or published without manual approval.

## How the Agents Are Connected

All requests enter through a single user/admin interface and go to the **REX AI Orchestrator / Router**, which directs each request to the right agent. The agents share common components: a knowledge base (RAG), LLM integration, a structured database or Google Sheets, external APIs and search tools, workflow automation, document storage, and logging and error handling.

```mermaid
flowchart TD
    UI[User / Admin Interface] --> ORCH[REX AI Orchestrator / Router]

    ORCH --> A1[REX Course Assistant]
    ORCH --> A2[Educational RFP Research Agent]
    ORCH --> A3[Curriculum & Accreditation Agent]
    ORCH --> A4[Document Generation Agent]
    ORCH --> A5[Marketing Agent]

    A3 -- curriculum data --> A4
    A3 -- accurate course information --> A5

    subgraph Shared Components
        KB[Knowledge Base / RAG]
        LLM[LLM Integration]
        DB[Structured Database / Google Sheets]
        API[External APIs / Search Tools]
        WF[Workflow Automation]
        DS[Document Storage]
        LOG[Logging and Error Handling]
    end

    A1 & A2 & A3 & A4 & A5 -.-> KB
```

Agent-to-agent links described in the project brief:
- The **Document Generation Agent** builds documents from curriculum data.
- The **Marketing Agent** connects with the **Curriculum Agent** to make sure campaign content uses accurate course information.

### Example Workflow

`New Course Created → Curriculum Approved → Marketing Agent Generates Campaign → Admin Reviews → Content Approved for Distribution`

## Key Rules

- Agents use the academy's approved data and never invent course details.
- The RFP agent only returns opportunities in Egypt and Saudi Arabia.
- A course is never claimed to be officially accredited without supporting evidence.
- Marketing content requires manual approval before sending or publishing.
- Lead information is saved only with the user's consent.
- Generated outputs must be traceable to their source data.

---

# REX Assistant: How It Works

The REX Assistant answers a lead's questions using only the academy's approved data. It never invents course details. When a fact is missing from the data, it says the fact is not stated and points the lead to the academy.

The system has two parts that meet in one place, the vector store:

- **Offline indexing** runs once, and again whenever the data files change. It turns the data files into searchable chunks.
- **Online pipeline** runs for every message from a lead. It searches the chunks and writes the answer.

```mermaid
flowchart LR
    subgraph Offline["Offline indexing (src/offline_indexing)"]
        D[4 data files] --> L[load] --> C[clean and join] --> K[chunk] --> M[metadata] --> E[embed] --> S[(Chroma vector store)]
        C -. gaps and notes .-> R[cleaning_report.md]
        M --> J[chunks.jsonl]
    end
    subgraph Online["Online pipeline (src/online_pipeline)"]
        Q[Lead's message] --> U[understand<br/>Groq] --> V[retrieve<br/>Chroma] --> A[answer<br/>Groq] --> P[Reply]
    end
    S --> V
```

## Offline Indexing

| Step | File | What it does |
|---|---|---|
| Load | `load.py` | Reads the 4 data files as they are, using Python's `json` and `csv` modules |
| Clean | `clean.py` | Removes invisible characters and extra spaces, fixes a known typo, standardises skill level and language, turns date text into dates, works out each schedule's status, and joins price, schedules and instructors onto each course. Missing values stay empty and are written to the cleaning report. |
| Chunk | `chunk.py` | Splits every course into 7 topic chunks: overview, outcomes, modules, audience and prerequisites, careers and tools, price and schedule, instructors. Module lists are packed into chunks of up to about 1,000 characters. Every chunk starts with the course title and id. A missing fact is written as "not stated in the academy documents". |
| Metadata | `metadata.py` | Attaches 17 fields to each chunk (level, department, price, duration, language and so on, plus the source file and update date) |
| Build | `build.py` | Runs the steps above and writes `data/processed/chunks.jsonl` and `data/processed/cleaning_report.md` |
| Embed | `embed.py` | Turns each chunk's text into a 384-number vector with the local `intfloat/multilingual-e5-small` model. It understands Arabic and English, and needs no API key. |
| Store | `store.py` | Saves text, vector and metadata in a local Chroma database at `data/vectorstore/` |

The result is 120 chunks, between 95 and 1,045 characters long.

## Online Pipeline

For each message from a lead:

1. **Understand** (`understand.py`). The language model, Groq, reads the conversation and returns an English search query plus the filters the lead stated clearly (level, budget, duration, teaching language, department, or one named course). The code checks every filter against the values that really exist in the data and drops invalid ones, for example a level the academy does not offer.
2. **Retrieve** (`retrieval.py`). Chroma keeps only the chunks that pass the filters and returns the 24 closest to the query by meaning. These are grouped by course and the best 3 courses are kept. For each one the overview, audience and price-and-schedule chunks are always added, plus up to 2 more matched chunks. If a modules chunk matched, all of that course's modules chunks are added, so a module list is never given in part.
3. **Answer** (`answer.py`). Groq receives these chunks as its only source, together with the rules and the conversation, and writes the reply.
4. **Chat** (`chat.py`). A terminal loop that keeps the conversation history. `/debug` shows the search query, the filters and the chunks used for each answer.

The language model is called twice per message, once to understand and once to answer. Searching and filtering run locally.

## Data Sources

| File | Content |
|---|---|
| `data/JSON/courses.json` | 16 courses: summary, level, duration, modules, outcomes, audience, prerequisites, accreditation and more |
| `data/JSON/instructors.json` | 15 instructors |
| `data/JSON/pricing_promotions.json` | Fees in EGP. No promotions are listed. |
| `data/schedules.csv` | 11 schedule rows with dates |
| `data/sources/*.pdf` | The two academy PDFs the data was extracted from. They are kept as the original source and are not read by the code. |

`data/faqs.md` and `data/admission_requirements.md` are in the folder but are **not used**. The FAQ text was generated by a language model from the PDFs and could contain errors, so the chatbot answers only from the four structured files above.

## Setup and Run

Requires Python 3.10 or newer.

```bash
pip install -r requirements.txt

# Create a free Groq key at https://console.groq.com and put it in a .env file in the repo root:
#   GROQ_API_KEY=gsk_...
# Optional: GROQ_MODEL=<model id>   (the default is openai/gpt-oss-20b)

python3 -m src.agent1.offline_indexing.build     # clean, chunk, write chunks.jsonl and the cleaning report
python3 -m src.agent1.offline_indexing.store     # embed the chunks and save them to data/vectorstore/
python3 -m src.agent1.online_pipeline.chat       # start the chatbot
```

Run every command from the repository root, as a module. The first `store` run downloads the embedding model (about 470 MB). Rerun `build` and `store` whenever a data file changes. The `.env` file and `data/vectorstore/` are git-ignored.

## Repository Structure

```
.
├── README.md
├── requirements.txt
├── data/
│   ├── JSON/                    courses, instructors, pricing
│   ├── schedules.csv
│   ├── sources/                 the original academy PDFs
│   └── processed/               generated: chunks.jsonl, cleaning_report.md
└── src/
    ├── offline_indexing/        load, clean, chunk, metadata, build, embed, store
    └── online_pipeline/         llm, understand, retrieval, answer, chat
```

## Design Decisions

- **The model never fills a gap.** Every missing fact is written into the chunk as "not stated", so the model can see it and report it.
- **Chunks follow the data's own structure.** The data is already organised into fields, so each topic gets its own chunk. This is predictable and needs no extra model.
- **Filters first, then meaning.** Filters enforce exact conditions such as level and budget. The embedding ranks by meaning, so an Arabic question can match English text.
- **Check what the model returns.** A filter chosen by the language model reaches the vector store only if its value exists in the data.
- **Metadata stays beside the text.** Only the chunk text is embedded. Level, price and source file are stored next to it for filtering and for citing the source.
- **Local embeddings, hosted language model.** Embedding needs no key or credit. Only the two Groq calls per message use the network.
- **Simple rules over fallbacks.** If the filters match nothing, the chatbot says no course matches. It does not silently ignore the lead's conditions.

## Chatbot Rules

The instructions given to the language model (`src/online_pipeline/answer.py`) say that it must:

- use only the retrieved information, and never invent prices, dates, instructors or offers;
- say plainly when a fact is not stated, and give the academy contact;
- reply in the language the lead writes in, Arabic or English;
- ask follow-up questions once before recommending, and not repeat them;
- recommend up to 3 courses with the price, duration and schedule status of each;
- never claim that something is true of several courses unless the data says so for each;
- tell a lead whose level is higher than the courses' level that none is more advanced;
- say when a listed schedule has ended, and never promise a start date.


