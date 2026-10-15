# REX AI – Smart Academy Multi-Agent System

AI Graduation Project for **Andalusia Academy**.

## About the Project

REX AI is an AI-powered multi-agent system that helps the academy automate its core operations using specialized AI agents. It is more than a chatbot: it consists of agents with clearly defined responsibilities, data exchange between them, and coordinated workflows. Each agent completes a real task from start to finish.

The project is a functional prototype (MVP) covering course recommendation, tender discovery, curriculum design, document generation, and marketing.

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
| 3 | **Curriculum Research & Accreditation Alignment Agent** | Researches, designs, and evaluates training curriculam |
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
