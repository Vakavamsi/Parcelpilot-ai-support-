# Product Note — ParcelPilot AI Support Agent

## Additional Client Problem: Proactive Issue Detection

### Why this problem?

The assessment identifies two additional problems: **Proactive Issue Detection** and **Trust & Reliability**. I chose Proactive Issue Detection as the primary additional feature because:

1. **Trust & Reliability is addressed throughout the core implementation** — source authority, conflict handling, uncertainty escalation, and citation are not add-on features, they're foundational design decisions baked into every component.

2. **Proactive detection solves a real operational gap**. The chatbot only helps when someone asks a question. Support teams need to see emerging problems *before* customers escalate. The dataset already contains signals:
   - Two P1 tickets with breached SLAs (TKT-501, TKT-505)
   - Recurring bulk upload issues (TKT-502 + TKT-451 + KI-208)
   - SwiftShip webhook delays (TKT-504 + KI-211)
   - Carrier fault patterns (RoadRunner on ORD-2002)

### Implementation

The issue detection module (`app/tools/issue_detection.py`) runs five detectors:

| Detector | What it finds | Priority |
|----------|---------------|----------|
| SLA Breach | Tickets past response target | Critical/High |
| SLA At-Risk | Tickets within 30 min of breach | High |
| Recurring Issues | Multiple tickets with similar keywords | Medium |
| Known Issue Correlation | Open tickets matching KI-208, KI-211 | Medium |
| Carrier Fault Pattern | Carriers with elevated fault rates | Medium/High |
| Cross-Account Impact | P1 incidents affecting multiple accounts | Critical |

All detectors respect authorization — agents only see issues for their assigned accounts.

### False Positive Trade-offs

- **Keyword-based recurring detection** will miss semantically similar but differently-worded tickets. For a production system, I'd use embedding similarity clustering instead.
- **Carrier fault rates** on small sample sizes (1-2 orders per carrier) are noisy. I'd require minimum 10 orders before flagging.
- **Known issue matching** uses keyword overlap (≥2 keywords). This can miss novel manifestations of known bugs.

### How Support Staff Should Act

1. **Critical SLA Breach** → Immediate escalation to manager. Contact customer proactively.
2. **Recurring Issues** → Investigate for common root cause. Link to known issues if applicable. Escalate to engineering.
3. **Carrier Patterns** → Flag with carrier management team. Review carrier SLA terms.
4. **Cross-Account Impact** → Activate incident management. Check for platform-wide issue.

---

## Future Product Roadmap

### Priority 1 — Highest Impact
1. **Real-time SLA monitoring dashboard** — visual overview of all open tickets with SLA countdown timers, color-coded by urgency
2. **Customer agreement auto-detection** — when a customer is identified, automatically surface their agreement terms alongside default policies
3. **Confidence scoring** — attach a reliability score to each response based on source quality, conflict detection, and data completeness

### Priority 2 — Medium Impact
4. **Conversation analytics** — track which types of questions the agent handles well vs. poorly, identify training gaps
5. **Escalation tracking** — follow up on escalated tickets, measure resolution time
6. **Multi-language support** — for international support teams

### Priority 3 — Future Vision
7. **Customer-facing agent** — the same source-authority and tool infrastructure could serve a customer-facing chatbot (with account-scoped access)
8. **Automated ticket triage** — classify incoming tickets by severity and route to appropriate agents
9. **Knowledge base maintenance** — detect when policy documents need updating based on support patterns

## What Was Intentionally Left Out

- **LangChain/LangGraph**: Added complexity without clear value for 3 tools and a simple agent loop
- **Persistent database**: Unnecessary for a dataset this size; in-memory is simpler and just as fast
- **Real authentication**: OAuth/OIDC would be production-correct but adds setup friction for a demo
- **Streaming responses**: Would improve UX but adds complexity to the tool-calling loop
- **Customer-facing chatbot**: The internal agent better demonstrates all assessment requirements

## Product Metric

**Metric: First-Contact Resolution Rate with Correct Source Authority**

Defined as: percentage of support queries where the agent provides a correct, source-cited answer on the first attempt without requiring human intervention or correction.

This metric matters because:
- It measures **real usefulness** — not just response time or satisfaction scores
- It captures **reliability** — incorrect answers (even fast ones) reduce trust and adoption
- The "correct source authority" qualifier ensures the agent isn't just pattern-matching but actually applying the right policy/agreement hierarchy
- It directly maps to the team's goal: reducing manual search across policies, agreements, and data

**Target**: 80%+ for policy questions, 95%+ for data lookup questions.
