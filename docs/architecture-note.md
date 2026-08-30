# Architecture Note — ParcelPilot AI Support Agent

## Agent Design

The agent uses an **LLM tool-calling loop** pattern. The LLM receives a system prompt encoding source-authority rules and behavioral guidelines, then iteratively selects from registered tools based on the user's question. Each tool call passes through an authorization layer before accessing data.

**Key design decision**: The agent orchestrator is a simple loop, not a complex graph or state machine. For the scope of this assessment (3 tools, well-defined operations), a loop with up to 10 iterations is sufficient and much easier to debug than an orchestration framework.

**Multi-step reasoning** happens naturally — the LLM calls `lookup_order`, then `lookup_account`, then `search_documents` for the agreement, then `search_documents` for the SOP, comparing results. No special-case routing is needed.

## Tool Design

### Tool 1: Document Search (`search_documents`)
Semantic search over 6 PDFs (~30 chunks) via ChromaDB with all-MiniLM-L6-v2 embeddings. Results are filtered by metadata (doc_type, customer_account, status) and sorted by authority level. Customer agreement chunks rank highest (authority_level=1), deprecated docs rank lowest (authority_level=5) and are excluded by default.

### Tool 2: Structured Data Lookup (`query_operational_data`)
Parameterized Python functions over Pandas DataFrames. Supports 9 operations: account/order/ticket lookup, orders/tickets by account, open tickets, and three deterministic calculations (cancellation eligibility, service credit, SLA status). Every query passes through `check_account_access()` before returning data.

### Tool 3: State-Changing Actions (`create_escalation`, `create_follow_up`)
Two-phase confirmation pattern. The tool creates a `ProposedAction` with a unique ID and returns it to the UI. The action is only executed when the user explicitly clicks Confirm. Duplicate confirmations are rejected. Actions expire after 5 minutes.

## Document Handling

**Extraction**: PyMuPDF extracts text from each PDF. Documents are chunked by numbered sections (regex: `\d+\.\s+[A-Z]`) with fallback to character-based splitting for large sections.

**Metadata**: Each chunk carries: source_file, doc_type, version, status (CURRENT/DEPRECATED/ACTIVE), customer_account, customer_name, effective_date, authority_level, page, section.

**Trade-off**: For 6 documents (1 page each), semantic search is arguably overkill — keyword search would work. However, semantic search demonstrates the approach that scales to a real corpus of hundreds of documents, and the overhead is negligible (30 chunks, ~2 seconds to index).

## Structured Data Handling

**Reference time**: All time-based calculations use `2026-08-16 11:00 IST` from the workbook README, not the system clock. This is critical for consistent SLA breach and delay calculations.

**Calculations are deterministic**: Cancellation eligibility, service credits, and SLA status are computed in Python with explicit business rules from the SOPs. The LLM does NOT perform arithmetic — it receives computed results and explains them.

**The data layer notes when customer agreements may override defaults** (via `check_customer_agreement: True` flags), prompting the LLM to call the document search tool to verify.

## Source Reliability

Derived from Support Policy v3, Section 1: *"When sources conflict, use the signed customer agreement first, then the current support policy, then current product documentation."*

### Deliberate traps in the dataset:
1. **TKT-450**: Historical resolution says INR 250 cancellation fee applied to Northstar after 30 minutes. **Wrong** — Northstar's agreement waives all cancellation fees for BOOKED shipments before pickup.
2. **TKT-451**: Historical resolution says Growth plan supports only 3,000 rows. **Wrong** — the product guide says 5,000 rows; 3,000 is a known bug (KI-208).

The system handles this by: (a) flagging all historical resolutions with `⚠️ HISTORICAL — may be incorrect`, (b) ranking customer agreements above defaults, and (c) including the authority hierarchy in the LLM's system prompt.

## Conflict Handling

When conflicting evidence is found:
1. **Detect**: The document search returns results sorted by authority. If a customer agreement and default policy disagree, both are returned.
2. **Resolve**: The LLM follows the authority hierarchy: agreement overrides policy overrides product docs.
3. **Explain**: The response cites both sources and explains which governs and why.
4. **Escalate**: If conflict cannot be resolved (e.g., missing data, ambiguous terms), the agent recommends human review.

## Major Technical Trade-offs

| Decision | Alternative | Rationale |
|----------|-------------|-----------|
| ChromaDB in-memory | Persistent DB, Pinecone | 30 chunks — no persistence needed. Rebuilds in <2s. |
| Local embeddings (MiniLM) | OpenAI embeddings | No API cost, no extra key needed, sufficient quality for 6 docs |
| Pandas over SQLite | SQLAlchemy + SQLite | 4 accounts, 6 orders, 7 tickets — Pandas is simpler |
| Streamlit over React | Custom React frontend | Faster to build, built-in session state, easy deployment |
| Simple agent loop | LangChain/LangGraph | No framework overhead, easier to debug, sufficient for 3 tools |
| OpenAI function calling | Custom parsing | Reliable structured output, minimal prompt engineering |
