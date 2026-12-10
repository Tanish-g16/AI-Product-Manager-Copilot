<div align="center">

<img src="assets/banner.gif" alt="Nexora — AI Product Manager Copilot" width="100%" />

# NEXORA — AI Product Manager Copilot

**From customer feedback to intelligent product decisions.**

![Internship](https://img.shields.io/badge/Infosys_Springboard-Virtual_Internship_7.0-007CC3?style=for-the-badge)
![Team](https://img.shields.io/badge/Team_01-5_Members-7C3AED?style=for-the-badge)
![Completion](https://img.shields.io/badge/Milestones-4%2F4_Completed-22C55E?style=for-the-badge)
![Domain](https://img.shields.io/badge/Domain-AI_%26_ML-0891B2?style=for-the-badge)

[Overview](#-overview) · [Features](#-product-capabilities) · [Architecture](#-architecture) · [Team](#-meet-the-team) · [Milestones](#-internship-journey)

</div>

## 🌐 Overview

**Nexora** is a collaborative AI engineering project developed during the Infosys Springboard Virtual Internship 7.0 by Team 1, a five-member team working across artificial intelligence, frontend engineering, backend development, data engineering and quality assurance.

Product teams receive fragmented feedback from customer reviews, support tickets and feature requests. Nexora is designed to turn these signals into structured, evidence-backed product intelligence, reducing manual analysis and supporting informed product decisions.

> Listen to customers. Discover what matters. Build with purpose.

## ✨ Product capabilities

| Module | Purpose | Final status (team reported) |
|---|---|---|
| Feedback ingestion | CSV, JSON and API ingestion, cleaning and deduplication | ✅ Completed |
| Sentiment analysis | Positive, neutral and negative feedback classification | ✅ Completed |
| Theme discovery | Editable taxonomy and TF-IDF + K-Means clustering | ✅ Completed |
| Pain-point intelligence | Severity ranking and supporting customer evidence | ✅ Completed |
| Feature request aggregation | Group related requests by product area | ✅ Completed |
| Trend analytics | Weekly/monthly rising, falling and stable trends | ✅ Completed |
| Insights dashboard | KPIs, sentiment, pain points and feature clusters | ✅ Completed |
| PRD and user-story generation | Editable requirements and acceptance criteria | ✅ Completed |
| Feature prioritization | RICE-style scoring and impact rationale | ✅ Completed |
| Conversational copilot | Workspace-grounded product questions | ✅ Completed |
| Roadmap and reporting | Product planning, visualization and summaries | ✅ Completed |

## 🧠 AI intelligence

The documented insight engine combines interpretable keyword taxonomy with TF-IDF and K-Means for unmatched feedback. Pain-point severity combines negative volume with negative share. Evidence quotes and sample-size indicators help users inspect the basis of recommendations.

The four-agent workflow covers:

| Agent | Responsibility |
|---|---|
| PRD agent | Draft product requirements, objectives and success metrics |
| User story agent | Generate user stories and acceptance criteria |
| Prioritization agent | Support transparent feature ranking and impact analysis |
| Product Q&A agent | Answer product questions using workspace evidence |

AI-generated recommendations are intended for human review, not autonomous product commitments.

## 🏗 Architecture

```mermaid
flowchart TD
    U[Product team] --> F[React frontend]
    F --> B[FastAPI backend]
    B --> V[Authentication and validation]
    V --> D[(MongoDB Atlas)]
    V --> A[Separate FastAPI AI service]
    A --> N[NLP and clustering]
    A --> L[LangChain / LLM integration]
    L --> G[Groq / Gemini / OpenRouter]
    N --> I[Evidence-backed insights]
    L --> I
    I --> B
```

**Processing pipeline:** Import → Normalize → Deduplicate → Classify → Cluster → Analyze → Review → Plan.

The architecture includes JWT bearer authentication, workspace-scoped authorization, Pydantic validation and an offline-first deterministic fallback design.

## 🛠 Technology stack

<div align="center">

![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![JavaScript](https://img.shields.io/badge/JavaScript-323330?style=for-the-badge&logo=javascript)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB_Atlas-00684A?style=for-the-badge&logo=mongodb&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge)
![Groq](https://img.shields.io/badge/Groq-F55036?style=for-the-badge)
![Gemini](https://img.shields.io/badge/Gemini-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white)
![OpenRouter](https://img.shields.io/badge/OpenRouter-6366F1?style=for-the-badge)
![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)

</div>

The badges describe the project technology stack. Individual provider validation results are not included.

## 👥 Meet the team

<div align="center">
<img src="assets/team.webp" width="100%" alt="Team 1 project infographic" />
</div>

| Member | Role | Ownership |
|---|---|---|
| **Tanish** | Team Leader & AI Lead | NLP, AI agents, clustering, generation and AI evaluation |
| **Deva** | Frontend Lead | React UI, dashboards, visualization and API integration |
| **Aiyush** | Backend Lead | FastAPI, authentication, REST APIs and orchestration |
| **Yashwant** | Database & Data Engineering Lead | MongoDB, ingestion, preprocessing and persistence |
| **Viay** | QA, Analytics & Integration Lead | Testing, scoring, reporting and integration |

## 📅 Internship journey

<div align="center">

![Progress](https://img.shields.io/badge/Overall_Progress-100%25-22C55E?style=for-the-badge)
![Milestones](https://img.shields.io/badge/Milestones_Completed-4_of_4-16A34A?style=for-the-badge)

**████████████████████ 100%**

</div>

| Milestone | Weeks | Deliverables | Status |
|---|---|---|---|
| 01 — Foundation & ingestion | 1–2 | Requirements, architecture, authentication, workspace management, feedback import and preprocessing | ✅ Completed |
| 02 — Product intelligence | 3–4 | Theme extraction, sentiment, pain points, feature clustering, trend analysis and insights dashboard | ✅ Completed |
| 03 — AI generation & prioritization | 5–6 | PRD generation, user stories, acceptance criteria, feature scoring and conversational copilot | ✅ Completed |
| 04 — Roadmap & final delivery | 7–8 | Roadmap visualization, reports, integration, testing, optimization, documentation and final demonstration | ✅ Completed |

### 🏆 Final project completion

All four milestones and their associated project deliverables have been completed, as reported by the team. Nexora represents the culmination of eight weeks of collaborative engineering during the Infosys Springboard Virtual Internship 7.0, bringing feedback intelligence, AI-assisted documentation, prioritization and roadmap planning together.

**4/4 milestones completed · 5 team members · 8-week journey · One integrated project**

## 🔍 Validation and limitations

Final completion status is based on the team's latest update, which supersedes the earlier Milestone 2 progress report. The final source code and test results were not supplied for independent verification. No production-readiness or measured model-accuracy claims are made here.

## 🚀 Getting started

Consult the repository's service-specific dependency files and configuration examples for setup. Configure database and LLM credentials locally using environment variables; never commit secrets. Exact startup commands depend on the final repository structure.

## 🙏 Acknowledgements

We thank Infosys Springboard and our internship mentors for the learning opportunity, technical guidance and feedback throughout this collaborative AI project.

<div align="center">

**Built collaboratively by Team 1 · Infosys Springboard Virtual Internship 7.0**

*Five minds. One vision. Intelligent product decisions.*

⭐ If you find this project useful, consider starring the repository.

</div>
