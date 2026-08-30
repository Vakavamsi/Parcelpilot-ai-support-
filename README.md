# ParcelPilot AI Support Intelligence Console

An AI-powered internal support operations assistant for ParcelPilot's customer operations team, built for the CalQuity AI Engineer hiring assessment.

---

## 📌 Problem Overview

ParcelPilot is a high-volume B2B logistics platform. Its 20-person customer operations team manually searches across policies, product documentation, custom enterprise customer agreements, past tickets, and operational databases to resolve customer inquiries and SLA-sensitive incidents. 

This system provides an **Internal Support Intelligence Console** that:
- Automates data lookups and policy cross-referencing.
- Strictly adheres to a 5-tier **Source Authority Hierarchy** (Customer Agreement > Current Policy/SOP > Product Guide > Historical Tickets > Deprecated).
- Enforces role-based data access in backend Python code (independent of LLM prompt compliance).
- Performs deterministic SLA and fee calculations using the dataset reference time.
- Employs a two-phase action confirmation workflow to prevent unauthorized or accidental state mutations.

---

## 🏛️ System Architecture

```
┌────────────────────────────────────────────────────────┐
│   Streamlit Support Console (Internal Operations UI)   │
│  (Operator context, investigation timeline, cards)     │
└───────────────────────────┬────────────────────────────┘
                            │
┌───────────────────────────▼────────────────────────────┐
│      Agent Orchestrator (Multi-Provider Loop)          │
│   Groq (openai/gpt-oss-120b) │ Gemini │ OpenAI         │
└───────────────────────────┬────────────────────────────┘
                            │
         ┌──────────────────┼──────────────────┐
         ▼                  ▼                  ▼
┌──────────────────┐ ┌────────────────┐ ┌────────────────┐
│ Document Search  │ │  Data Lookup   │ │ Action Tool    │
│ (ChromaDB RAG)   │ │  (Pandas/Calc) │ │ (Two-Phase)    │
└────────┬─────────┘ └────────┬───────┘ └────────┬───────┘
         │                    │                  │
┌────────▼────────────────────▼──────────────────▼───────┐
│        Python Backend Security & Access Control        │
│   (Role-based, account-scoped, security filtering)     │
└─────────────────────────────┬──────────────────────────┘
                              │
┌─────────────────────────────▼──────────────────────────┐
│                   ParcelPilot Data                     │
│  Excel Workbook │ ChromaDB Vectors │ Action Store      │
└────────────────────────────────────────────────────────┘
```

---

## 🛠️ Required Tools & Capabilities

| Tool | Purpose | Security & Governance |
|------|---------|-----------------------|
| `search_documents` | Semantic search over policies, SOPs, agreements, product docs | Customer agreements filtered by user's assigned accounts; authority level tagged on all results |
| `query_operational_data` | Account/order/ticket lookups + deterministic calculations (SLA status, cancellation fees, service credits) | Enforces account scoping on every query; blocks security-sensitive tickets (e.g. API keys) from standard agents |
| `create_escalation` / `create_follow_up` | State-changing operations | Creates pending proposal token; requires explicit user confirmation via UI card |
| `issue_detection` | Proactive issue detector | Identifies SLA breaches, recurring complaints, carrier fault patterns, and known issues (KI-208, KI-211) |

---

## ⚖️ Source Authority Hierarchy

When policies or records conflict, the system strictly applies this governing precedence:

1. **Signed Customer Agreement (Authority Level 1 — Highest)**: Custom contract terms (e.g., Northstar fee waivers, LumenWorks custom credits) strictly override default policies.
2. **Current Policy / SOP (Authority Level 2)**: Governing standard operational rules (e.g., *Support Policy v3*, *Cancellation and Service Credit SOP v4*).
3. **Current Product Documentation (Authority Level 3)**: Official technical specifications and limits (*Product Operations Guide*).
4. **Historical Tickets (Authority Level 4 — Context Only)**: Past ticket resolutions may contain outdated or erroneous statements (e.g., TKT-450 or TKT-451). Historical resolutions **never** override current policy or agreements.
5. **Deprecated Documents (Authority Level 5 — Excluded)**: Outdated documents (e.g., *Support Policy v2*) are excluded by default from active decision-making.

---

## 🔒 Security & Access Control

Authorization is enforced in the **Python backend / tool layer**, not in the LLM prompt. A malicious prompt injection or confused LLM cannot bypass access checks.

| Role | Permitted Scope | Specific Capabilities |
|------|-----------------|-----------------------|
| `support_agent` | Assigned accounts only (e.g., Rohit: ACCT-001/003/004; Maya: ACCT-001/002) | Query assigned data, search general docs & assigned agreements, propose actions |
| `support_manager` | All accounts (Priya Mehta) | Full data access, approve high-value service credits (> ₹1,000) |
| `operations_admin` | All accounts (Ops Admin) | Full data access, access security-sensitive incident tickets (e.g., TKT-505 API key leak) |

---

## ⚡ Deterministic Calculations & Time Handling

All time-based computations (SLA elapsed times, pickup delay thresholds, cancellation eligibility windows) are performed in **deterministic Python backend code** using the official dataset snapshot reference time:
- **Reference Time**: `2026-08-16 11:00 Asia/Kolkata` (`2026-08-16 11:00:00+05:30`)
- The host system clock is **never** used for dataset calculations.

---

## 🚀 Setup & Execution Guide

### 1. Prerequisites
- Python 3.11, 3.12, or 3.13
- API Key for **Groq**, **Google Gemini**, or **OpenAI**

### 2. Installation
```powershell
# Clone or navigate to the repository folder
cd Calquality

# Install Python dependencies
pip install -r requirements.txt
```

### 3. Environment Variables
Copy `.env.example` to `.env` and set your credentials:

```env
# Default: Groq (ultra-low latency)
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-120b

# Alternative: Google Gemini
# LLM_PROVIDER=google
# GOOGLE_API_KEY=your_gemini_api_key_here
# GOOGLE_MODEL=gemini-2.0-flash

# Alternative: OpenAI
# LLM_PROVIDER=openai
# OPENAI_API_KEY=your_openai_api_key_here
# OPENAI_MODEL=gpt-4o
```

### 4. Running the Support Console
Launch the application using either command:

```powershell
streamlit run streamlit_app.py
```
*or*
```powershell
streamlit run app/ui/chat.py
```
Open your browser at `http://localhost:8501`.

---

## 🧪 Automated Testing

The repository includes **117 automated unit, security, integration, and scenario tests**:

```powershell
python -m pytest tests/ -v
```

### Test Suite Breakdown:
- `tests/test_data.py` (23 tests): Excel loading, account/order/ticket lookups, deterministic math calculations.
- `tests/test_security.py` (19 tests): Role permissions, cross-account isolation, security-sensitive ticket blocking.
- `tests/test_actions.py` (10 tests): Two-phase confirmation, cancellation, duplicate rejection, audit logging.
- `tests/test_tools.py` (19 tests): Tool routing, error handling, permission checks.
- `tests/test_retrieval.py` (14 tests): PDF chunking, authority ranking, deprecated exclusions.
- `tests/test_agent.py` (7 tests): Orchestrator initialization, multi-turn tool calling, response sanitization (no CoT leakage).
- `tests/test_issue_detection.py` (6 tests): Proactive SLA breaches, carrier patterns, known issue correlations.
- `tests/test_assessment_scenarios.py` (19 tests): Comprehensive end-to-end coverage of all 14 assessment scenarios.

---

## 📄 Key Deliverables Documentation

Detailed design notes and analysis are located in the `docs/` directory:
- [`docs/architecture-note.md`](docs/architecture-note.md): Architecture deep dive (Agent loop, RAG, Data, Precedence, Trade-offs).
- [`docs/product-note.md`](docs/product-note.md): Product note on Proactive Issue Detection, metrics, omissions, and roadmap.
- [`docs/demo-script.md`](docs/demo-script.md): 5-minute structured video demo script.
- [`docs/requirements-matrix.md`](docs/requirements-matrix.md): 22-point requirement traceability matrix.
- [`docs/data-analysis.md`](docs/data-analysis.md): Initial data pack audit and identified conflict traps.

---

## 🤖 AI Tools Disclosure

This submission was designed and developed with assistance from Google Antigravity. AI was utilized for boilerplate code generation, test authoring, and documentation refinement. All code, data models, calculations, and security controls were verified against the official CalQuity assessment criteria and candidate data pack. No answers or operational records are hard-coded.
