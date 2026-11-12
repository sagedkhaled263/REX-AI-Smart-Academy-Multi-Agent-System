# REX AI Orchestrator

The orchestrator is the single entry point between the **User / Admin interface** and the five agents, as the project
brief's architecture (section 4) describes. It decides which agent handles a message, asks the questions an agent
still needs, remembers what is waiting for a human decision, and hands results from one agent to the next.

## What the brief asks for, and where it is

| Brief | In the code |
|---|---|
| UI -> Orchestrator / Router -> specialised agents (section 4) | `src/orchestrator/graph.py`, shown in the Admin portal as **Orchestrator** (`app/orchestrator_page.py`) |
| Example workflow: New Course -> Curriculum Approved -> Campaign -> Admin Reviews -> Approved (Agent 5) | workflow 1 below, `test_the_whole_course_launch_workflow_from_the_brief` |
| Documents are built from curriculum data (Agent 4) | workflow 2 below |
| Manual approval before sending or publishing (Agent 5) | every draft waits for an explicit **approve**; nothing is sent automatically |
| At least one connected workflow between two or more agents (section 8) | workflows 1 and 2 |
| Use stored information instead of asking again (section 10, implementation note) | the approved curriculum, and details in the message, pre-fill the questions |
| Handle common errors and invalid inputs (Sprint 3) | an agent that is down, a missing key, a wrong answer, a refused approval: see "Errors" |
| Every major feature has a demonstrable test case (section 8) | `tests/orchestrator/` (39 tests) |

## Architecture

```mermaid
flowchart TD
    UI["User / Admin interface<br/>(Streamlit)"] --> ORCH

    subgraph ORCH["REX AI Orchestrator (LangGraph)"]
        D["decide<br/>role + router"] --> C[chat]
        D --> T[tenders]
        D --> F["flow<br/>(answering questions)"]
        D --> S["start_flow<br/>(curriculum / document / campaign)"]
        D --> R["review<br/>(approve / changes)"]
        D --> ST[status]
        D --> M["meta<br/>(help / cancel / unsure)"]
    end

    C --> A1[Agent 1: REX Assistant]
    T --> A2[Agent 2: Tender Research]
    F --> A3[Agent 3: Curriculum]
    S --> A3
    S --> A4[Agent 4: Documents]
    S --> A5[Agent 5: Marketing]
    R --> A3
    R --> A4
    R --> A5
    A3 -- "approved curriculum" --> A4
    A3 -- "approved curriculum" --> A5
```

* **Lead (public chat):** always goes to Agent 1. A lead can never reach Agents 2-5, whatever they type.
* **Admin:** the **model decides** which branch handles the message. It sees the message, the drafts waiting for a decision,
  the curriculum just approved and the last few turns of the conversation (so "write the modules in Arabic" is understood
  as a reaction to the draft just shown). The code only *validates* the answer (countries, categories, language, which
  draft is meant, no "approve" when nothing is waiting); it never overrides the model. Plain keyword rules (English and
  Arabic) exist only as an offline safety net, used when there is no model or the call fails.
* **Questions:** Agents 3, 4 and 5 use the scripted intake of the Form/Chat mode (`src/intake`). The orchestrator
  pre-fills what it already knows, so it does not ask again.
* **Review by chat:** "approve" and "change ..." go to the agent's own review. The agent keeps the final say: if its
  validators refuse an approval, the admin is told why and the draft stays waiting.

## Routing

| The admin says (examples) | Goes to |
|---|---|
| "how much is the Flutter course?", "which course suits a nurse?" | Agent 1 |
| "find training tenders in Egypt", "ابحث عن مناقصات في مصر" | Agent 2 (countries and categories read from the message) |
| "create a curriculum for Medical Coding" | Agent 3 questions, then the draft |
| "write a participant guide in Arabic" | Agent 4 questions (type and language pre-filled), then the draft |
| "create a LinkedIn campaign" | Agent 5 questions (platform pre-filled), then the draft |
| "a curriculum for Data Engineering, a campaign and a document for it" | all three, one at a time, in order (see below) |
| "approve", "yes", "change module 2 to include SQL", "reject" | the draft that is waiting |
| "what's waiting for me?" | status |
| "help", anything unclear | a short list of what it can do |

## Nothing the message already says is asked again

For curriculum, document and campaign requests the router returns `Plan.details`: every answer the message states, keyed
by the question it answers (`ANSWER_KEYS` in `schemas.py`, the keys of the Agent 3/4/5 intakes). "A LinkedIn campaign for
students, I want leads" fills platform, audience and objective. Each value goes through the question's **own parser**, or
a unique word of an option's label, so a wrong or invented value is ignored and that question is simply asked. The reply
lists what was taken from the message, and the final summary shows every answer for a check (`change N` edits one).

Also handled: a course named in the message is matched against the approved curricula (one match = used, several = only
those are offered, none = explained); a single approved course is used without asking; while a request is open, the router
sees the open question and decides whether a message answers it or asks something else (side questions are answered,
then the open question is shown again).

## Several requests in one message

The model returns `Plan.tasks`, the list of creation requests in the message (`curriculum`, `document`, `marketing`).
Code validates it and puts the curriculum first, because the other two are built from the approved curriculum. The
first request starts at once; the rest wait in `Session.queue`. Each time the admin **approves** a draft, the next
request starts automatically, pre-filled with the curriculum just approved, and only asks what is still missing.
Nothing is approved for the admin. **exit** or a rejected/failed draft drops the rest of the queue.
The keyword safety net detects several requests too when there is no model.

## Workflow 1: curriculum -> campaign (the brief's example)

```mermaid
sequenceDiagram
    actor Admin
    participant O as Orchestrator
    participant A3 as Agent 3
    participant A5 as Agent 5
    Admin->>O: create a curriculum for Medical Coding
    O->>Admin: audience? level? outcomes? hours? ...
    Admin->>O: answers, then "yes"
    O->>A3: start(CurriculumRequest)
    A3-->>O: draft (in review)
    O->>Admin: draft + "approve, or tell me what to change"
    Admin->>O: approve
    O->>A3: review(approve)
    A3-->>O: approved + PDF
    O->>Admin: approved. Next: a campaign or a document?
    Admin->>O: create a LinkedIn campaign
    O->>Admin: "Using the curriculum you just approved" + remaining questions only
    Admin->>O: answers, then "yes"
    O->>A5: start(Brief with that curriculum)
    A5-->>O: campaign draft (awaiting approval)
    Admin->>O: approve
    O->>A5: approve
    A5-->>O: approved (or the reasons it refuses)
    O->>Admin: approved. Copy and publish it yourself: nothing is sent automatically
```

## Workflow 2: curriculum -> document

Same start. After the curriculum is approved: *"write a participant guide in Arabic"*. The orchestrator starts Agent 4
with the approved curriculum already chosen, the document type and language already filled, and asks only what is
left (the reader audience, optional instructions). Approving returns the PDF.

## Example conversation

```
Admin:  create a curriculum for Medical Coding Fundamentals
REX:    Who is the target audience?   (the title was taken from the message)
...     (level, outcomes, hours, optional questions, summary)
Admin:  yes
REX:    Draft curriculum ready: Medical Coding Fundamentals. 2 modules, 10 hours ... Reply approve, or tell me what to change.
Admin:  approve
REX:    Curriculum approved. Next, I can write a marketing campaign or a document for it.
Admin:  create a LinkedIn campaign
REX:    Using the curriculum you just approved: Medical Coding Fundamentals. Who do you want to reach?
```

## Errors and safety

* A missing key (Groq, Tavily) disables **only that agent**, with a clear message; the others keep working.
* An unexpected error in an agent becomes "Something went wrong with ...  Nothing was approved or sent"; the chat continues.
* A wrong answer to a question is explained and asked again. **exit** stops a request at any time.
* Nothing is auto-approved. A campaign cannot be approved while Agent 5's checks fail (for example numbers that are not in the course facts).
* After a restart, curricula and campaigns still waiting for review are listed again (the agents keep them in their own databases).
* Each conversation has its own lock: a long tender search by an admin never makes a lead's chat wait.

## Running it

```
streamlit run app/main.py        # Admin -> Orchestrator
```

Needs the keys of the agents you use (`GROQ_API_KEY`, `TAVILY_API_KEY`) in `.env`. Without `GROQ_API_KEY` the
router still works with its keyword rules.

## Test cases (`python -m pytest tests/orchestrator -q`)

| Area | What is checked |
|---|---|
| Role gate | a lead reaches Agent 1 only; an unknown role is treated as a lead |
| Routing | English and Arabic requests; the model's plan is validated and final; the model sees the waiting drafts and the recent conversation; keyword rules only when there is no model or it fails |
| Agent 3 | title taken from the message; questions; wrong answers; approve returns the PDF and offers next steps; "change ..." reaches the agent as feedback |
| Workflow 1 | campaign built from the approved curriculum; approval is the admin's choice; the agent's refusal is shown; no approved curriculum -> clear message |
| Workflow 2 | document built from the approved curriculum; PDF on approval |
| Whole brief workflow | curriculum -> approved -> campaign -> approved -> document -> approved, in one test |
| Real agents | the same workflows against the real Agent 3, 4, 5 graphs and a real SQLite history (only models, search and PDF faked) |
| Several drafts | asks which one; "approve the campaign" picks it |
| Errors | missing key; unexpected error; "approve" with nothing waiting |
| Restart | waiting drafts are listed again |
| Concurrency | a long search in one session does not block another |
| UI | the Streamlit Admin portal driven with `AppTest` |
