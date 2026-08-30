# Demo Script — ParcelPilot AI Support Agent (~5 minutes)

## 0:00–0:30 — Problem + Product

**Say:**

"ParcelPilot is a B2B logistics platform where a 20-person support team handles hundreds of requests weekly. They manually search across policies, customer agreements, product documentation, and operational data to resolve issues. The information base is imperfect — some documents are outdated, customer agreements override defaults, and past ticket resolutions may be wrong.

I built an AI-powered internal support agent that helps authorized staff investigate customer issues, apply the right policies with source-authority awareness, and take actions with safeguards."

## 0:30–1:15 — Architecture

**Say:**

"The architecture is a modular Python application with four layers."

**Show the architecture diagram from README/architecture note.**

"At the top, a Streamlit chat interface. Below that, an LLM agent orchestrator that uses function calling to select between three tools:

1. **Document Search** — semantic search over policies, SOPs, and customer agreements using ChromaDB and local embeddings
2. **Operational Data Lookup** — parameterized queries over the Excel dataset with deterministic calculations for SLA, cancellation, and service credits
3. **Action Tools** — escalation and follow-up creation with two-phase confirmation

Critically, authorization is enforced in the tool layer, not the LLM prompt. The LLM cannot bypass access controls."

## 1:15–3:30 — Live Demo

### Demo 1: Basic Retrieval (30s)
**As Priya (Support Manager)**

**Ask:** "What are the default P1 SLA response targets?"

**Say:** "Notice the tool activity — it searched the documents and correctly pulls from Support Policy v3, the current version, not the deprecated v2. It cites the source."

### Demo 2: Multi-Step Investigation (45s)
**Ask:** "Can Northstar cancel ORD-1001 without a cancellation fee? Explain why."

**Say:** "Watch the tool chain — it looks up the order, identifies the account, checks the cancellation SOP, then retrieves Northstar's enterprise agreement. The default policy would charge INR 250 after 30 minutes, but Northstar's agreement explicitly waives cancellation fees for BOOKED shipments before pickup. The agent correctly applies the customer agreement over the default."

### Demo 3: Source Conflict (30s)
**Say:** "This is a deliberate test. There's a historical ticket TKT-450 where an agent incorrectly told Northstar that a INR 250 fee applied. Our system flags historical resolutions as unreliable and cross-references against the actual agreement."

### Demo 4: Structured Data + Calculation (30s)
**Ask:** "Is LumenWorks eligible for a service credit on ORD-2002?"

**Say:** "The agent calculates the pickup delay deterministically — 4.5 hours past window, carrier at fault, no customer fault. Under the default policy, credit would be INR 240. But it checks LumenWorks' agreement, which has a 4-hour threshold and fixed INR 300 credit. The agreement overrides the default."

### Demo 5: Action + Confirmation (30s)
**Ask:** "Escalate TKT-501 — it's a P1 and the SLA is breached."

**Say:** "The agent proposes the escalation but does NOT execute it. I see the details — ticket, reason, priority — and must click Confirm. Let me confirm... Done. If I try to confirm again, it rejects the duplicate. And if I had clicked Cancel, nothing would have happened."

### Demo 6: Access Control (30s)
**Switch to Rohit (Support Agent)**

**Ask:** "Show me ACCT-002's orders."

**Say:** "Access denied. Rohit isn't assigned to ACCT-002. This is enforced in the data layer, not the prompt. Even if someone prompt-injected the LLM to ignore restrictions, the tool function would still reject the request."

## 3:30–4:20 — Technical Decisions

**Say:**

"Key technical decisions:

1. **Source authority** is derived from the actual documents — Support Policy v3 explicitly states the hierarchy: customer agreement first, then current policy, then product docs. Historical tickets are context only.

2. **Calculations are deterministic** — SLA status, cancellation eligibility, and service credits are computed in Python, not by the LLM. The LLM explains the results but doesn't do the math.

3. **No hard-coded answers** — the system loads and reasons over the data dynamically. The evaluator can test different records and the system will handle them.

4. **Simple architecture** — no LangChain, no complex orchestration graph. A tool-calling loop with 3 tools is sufficient and much easier to debug."

## 4:20–5:00 — Additional Problem + Future

**Say:**

"Beyond the chatbot, I built proactive issue detection — analyzing the dataset for SLA breaches, recurring complaints, known issue correlations, and carrier patterns. In this dataset, it identifies:
- Two P1 SLA breaches (TKT-501, TKT-505)
- Recurring bulk upload issues linked to known bug KI-208
- SwiftShip webhook delays matching KI-211

For the future, I'd prioritize: a real-time SLA dashboard, customer agreement auto-surfacing, and confidence scoring on responses. The architecture is modular enough that adding a customer-facing chatbot with account-scoped access would reuse 90% of the existing tools.

The metric I'd track: **First-Contact Resolution Rate with Correct Source Authority** — what percentage of queries get the right answer, from the right source, on the first try."
