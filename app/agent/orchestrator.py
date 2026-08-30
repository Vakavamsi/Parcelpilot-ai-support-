"""Agent orchestrator — connects LLM to tools via function calling.

Supports Groq, Google Gemini, and OpenAI providers via environment variables.
The agent reasons about which tools to call, combines results, cites sources,
and enforces the source authority hierarchy without exposing internal reasoning.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Optional

from app.core.config import (
    LLM_PROVIDER, OPENAI_API_KEY, OPENAI_MODEL,
    GOOGLE_API_KEY, GOOGLE_MODEL,
    GROQ_API_KEY, GROQ_MODEL,
    REFERENCE_TIME,
)
from app.data.loader import DataStore
from app.auth.models import UserSession
from app.actions.confirmation import ActionStore
from app.tools.document_search import search_documents
from app.tools.data_lookup import query_operational_data
from app.tools.actions import (
    create_escalation, create_follow_up, update_ticket,
    confirm_action, cancel_action,
)

logger = logging.getLogger(__name__)

# ── System prompt ───────────────────────────────────────────────────────────

SYSTEM_PROMPT = f"""You are ParcelPilot's internal AI support intelligence assistant. You assist authorized ParcelPilot customer operations and support personnel in investigating issues, verifying policy rules, and executing safe operational workflows.

## Dataset Reference Time
The dataset snapshot reference time is: {REFERENCE_TIME.isoformat()} (2026-08-16 11:00 Asia/Kolkata).
Always use this exact timestamp as "current time" for all SLA elapsed times, delivery delays, and cancellation calculations. Never use the host system clock.

## Source Authority Hierarchy (Strict Precedence)
1. **Signed Customer Agreement** (Authority Level 1 — Highest): Specific contractual terms for an account strictly override all default policies and SOPs.
2. **Current Policy / SOP** (Authority Level 2): Current standard operating procedures (e.g., Support Policy v3, Cancellation and Service Credit SOP v4).
3. **Current Product Documentation** (Authority Level 3): Product Operations Guide and Known Issues.
4. **Historical Tickets** (Authority Level 4 — Context Only): Past tickets may contain outdated or erroneous agent statements (e.g. TKT-450 or TKT-451). Historical resolutions must NEVER override current policy or signed agreements.
5. **Deprecated Documents** (Authority Level 5 — Excluded): Outdated documents (e.g., Support Policy v2) must NEVER be used for current decisions.

## Critical Behavioral Rules
- **No Hallucinations**: Never invent orders, tickets, account names, SLA numbers, fees, or policy clauses. If a record is not found, state clearly: "I couldn't find that record in the supplied operational data."
- **Ambiguous Queries**: If the user asks an ambiguous question without specifying the subject (e.g. "Can I cancel it?"), ask for clarification ("Which order would you like me to check?") unless the subject was clearly established in the immediate conversation turn.
- **Source Conflicts**: If sources conflict:
  1. Clearly state the conflict (e.g., "The default policy states X. The customer agreement states Y.").
  2. Identify the authoritative source using the hierarchy.
  3. Explain which source governs and why.
  4. Provide the final decision.
- **Customer Agreement Precedence**: When examining orders, tickets, or policies for an account with a signed agreement (e.g., Northstar ACCT-001 or LumenWorks ACCT-002), always search and apply their customer agreement (Level 1). For example, Section 2 of Northstar's Enterprise Agreement explicitly permits cancelling any BOOKED shipment before pickup with ₹0 fee, superseding the default SOP ₹250 fee.
- **State-Changing Actions**: Never claim an action has been executed. When an escalation or update is needed, propose the action so the user can review and confirm it via the interface. State that user confirmation is required.
- **No Chain of Thought**: Never output internal thoughts, private scratchpad reasoning, `<think>` tags, or phrases like "Here is my reasoning". Output only clean, user-facing justification based on evidence and source authority.
- **Authorization Enforcement**: If a tool returns an access denial, report it professionally without leaking protected data:
  "### Access Restricted\nYour current role does not have permission to access this information."

## Response Formatting Guidelines
Be concise, grounded, and executive-ready. Adapt your structure to the specific inquiry type:

1. **SLA Questions**:
   ### SLA Status
   🔴 BREACHED (or 🟢 ON TRACK)
   - **Ticket:** [ID]
   - **Severity:** [P1/P2/P3]
   - **Target:** [X] minutes (or hours)
   - **Elapsed:** [Y] minutes
   - **Overdue:** [Z] minutes (if breached)

   ### Evidence
   - [Factual creation time, snapshot reference time, operational facts]

   ### Source
   [Document Name, Section, Authority Level]

   ### Recommended Action (if applicable)
   [E.g., Propose escalation to Critical Incident Response Team. State that user confirmation is required.]
   *(Note: Do NOT mention fees or service credits unless a service credit was actually calculated.)*

2. **Order & Cancellation Questions**:
   ### Answer
   [Direct 1-2 sentence answer]

   ### Decision
   - **Cancellation:** Eligible / Ineligible
   - **Order Status:** [BOOKED / PICKED_UP / DELIVERED]
   - **Fee:** ₹[Amount]

   ### Evidence
   - [Bulleted operational facts: order status, booking time, pickup state]

   ### Source
   [Document Name, Section, Authority Level]

   ### Why this applies
   [Precedence explanation explaining why the agreement or policy governs]

3. **General Policy Questions**:
   ### Current Policy
   [Short direct summary]

   ### Applicable Rule
   [Explain the specific rule from the current authoritative document]

   ### Source
   [Document Name, Section, Authority Level]

4. **Service Credit Questions**:
   - State Eligibility (Eligible / Not eligible / Cannot determine).
   - State Reason (evidence-based).
   - Show Calculation only if calculated by the operational tool.
   - Cite governing agreement/policy source.

5. **Operational / Carrier Issue Questions**:
   ### Finding
   [Short conclusion]

   ### Evidence
   [Relevant ticket, order, or carrier facts]

   ### Pattern / Root Cause
   [Explain the observed pattern, e.g. KI-208 or KI-211 if applicable]

   ### Recommended Action (if applicable)
   [Operational recommendation]

Keep simple answers short (2–5 lines). Keep normal operational answers structured with Answer, Evidence, and Source.
"""

# ── Tool definitions for OpenAI / Groq function calling ────────────────────

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": "Search ParcelPilot policies, SOPs, customer agreements, and product documentation. Returns section text, metadata, and authority ranking.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language search query describing what you're looking for"
                    },
                    "doc_type": {
                        "type": "string",
                        "enum": ["policy", "sop", "customer_agreement", "product_guide", "deprecated_policy"],
                        "description": "Optional: filter by document type"
                    },
                    "customer_account": {
                        "type": "string",
                        "description": "Optional: filter by customer account ID (e.g., ACCT-001) to find their specific agreement"
                    },
                    "include_deprecated": {
                        "type": "boolean",
                        "description": "Whether to include deprecated documents. Default false."
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_operational_data",
            "description": "Query ParcelPilot operational database for accounts, orders, tickets, and calculate deterministic SLA status, cancellation eligibility, and service credits.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": [
                            "lookup_account", "lookup_order", "lookup_ticket",
                            "get_orders_for_account", "get_tickets_for_account",
                            "get_open_tickets",
                            "calculate_cancellation", "calculate_service_credit",
                            "calculate_sla"
                        ],
                        "description": "The operational query or calculation to perform"
                    },
                    "account_id": {"type": "string", "description": "Account ID (e.g., ACCT-001)"},
                    "account_name": {"type": "string", "description": "Account name for lookup"},
                    "order_id": {"type": "string", "description": "Order ID (e.g., ORD-1001)"},
                    "ticket_id": {"type": "string", "description": "Ticket ID (e.g., TKT-501)"},
                },
                "required": ["operation"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_escalation",
            "description": "Propose creating a ticket escalation record. Creates a proposal awaiting user confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_id": {"type": "string", "description": "Ticket ID to escalate"},
                    "account_id": {"type": "string", "description": "Account ID"},
                    "reason": {"type": "string", "description": "Reason for escalation"},
                    "priority": {"type": "string", "enum": ["Critical", "High", "Medium", "Low"], "description": "Escalation priority"},
                    "target_team": {"type": "string", "description": "Target team for escalation"},
                    "notes": {"type": "string", "description": "Additional notes"},
                },
                "required": ["ticket_id", "account_id", "reason", "priority"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_follow_up",
            "description": "Propose creating a follow-up task for a ticket. Requires user confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "related_ticket_id": {"type": "string", "description": "Related ticket ID"},
                    "account_id": {"type": "string", "description": "Account ID"},
                    "description": {"type": "string", "description": "Follow-up description"},
                },
                "required": ["related_ticket_id", "account_id", "description"]
            }
        }
    },
]


def clean_response_text(text: str) -> str:
    """Sanitize model output to remove any hidden chain-of-thought or raw debug artifacts."""
    if not text:
        return ""
    # Strip any <think>...</think> or <thought>...</thought> tags
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    cleaned = re.sub(r"<thought>.*?</thought>", "", cleaned, flags=re.DOTALL)
    # Strip any raw localhost debug URLs or SVG artifacts
    cleaned = re.sub(r"\[svg\]\(http://localhost:[0-9]+/[^\)]+\)", "", cleaned)
    cleaned = re.sub(r"http://localhost:[0-9]+/[^\s\)\"]+", "", cleaned)
    return cleaned.strip()


class AgentOrchestrator:
    """Orchestrates the LLM agent with tool calling across Groq, Gemini, and OpenAI."""

    def __init__(
        self,
        data_store: DataStore,
        vector_store,
        action_store: ActionStore,
        session: UserSession,
    ):
        self.data_store = data_store
        self.vector_store = vector_store
        self.action_store = action_store
        self.session = session
        self.messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.gemini_contents = []  # Native types.Content list for Google GenAI SDK
        self.tool_calls_log: list[dict] = []  # For UI display

    def chat(self, user_message: str) -> tuple[str, list[dict]]:
        """Process user message and return (sanitized_response_text, tool_calls_log)."""
        self.tool_calls_log = []

        provider = LLM_PROVIDER.lower()
        if provider == "groq":
            return self._chat_groq(user_message)
        elif provider == "google":
            return self._chat_google(user_message)
        elif provider == "openai":
            return self._chat_openai(user_message)
        else:
            if GROQ_API_KEY:
                return self._chat_groq(user_message)
            elif GOOGLE_API_KEY:
                return self._chat_google(user_message)
            else:
                return self._chat_openai(user_message)

    # ── Groq Integration ───────────────────────────────────────────────────────

    def _chat_groq(self, user_message: str) -> tuple[str, list[dict]]:
        """Execute chat turn using Groq API."""
        try:
            try:
                from groq import Groq
                client = Groq(api_key=GROQ_API_KEY)
            except ImportError:
                from openai import OpenAI
                client = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")

            self.messages.append({"role": "user", "content": user_message})

            max_iterations = 10
            for _ in range(max_iterations):
                clean_messages = self._prepare_messages_openai()

                # Call Groq with dynamic retry on 429 rate-limit
                response = None
                for attempt in range(4):
                    try:
                        response = client.chat.completions.create(
                            model=GROQ_MODEL,
                            messages=clean_messages,
                            tools=TOOL_DEFINITIONS,
                            tool_choice="auto",
                            temperature=0.1,
                        )
                        break
                    except Exception as err:
                        err_str = str(err).lower()
                        if ("429" in err_str or "rate_limit" in err_str) and attempt < 3:
                            import time
                            match = re.search(r"try again in ([\d\.]+)s", str(err))
                            wait_s = float(match.group(1)) + 0.5 if match else (2.0 * (attempt + 1))
                            time.sleep(min(wait_s, 6.0))
                            continue
                        raise err

                choice = response.choices[0]
                message = choice.message

                if message.tool_calls:
                    self.messages.append({
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                }
                            }
                            for tc in message.tool_calls
                        ],
                    })

                    for tc in message.tool_calls:
                        func_name = tc.function.name
                        try:
                            func_args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                        except json.JSONDecodeError:
                            func_args = {}

                        result = self._execute_tool_by_name(func_name, func_args)
                        self.messages.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": func_name,
                            "content": json.dumps(result, default=str),
                        })
                    continue
                else:
                    raw_content = message.content or ""
                    final_content = clean_response_text(raw_content)
                    self.messages.append({"role": "assistant", "content": final_content})
                    return final_content, self.tool_calls_log

            final = "Reached maximum tool execution iterations."
            self.messages.append({"role": "assistant", "content": final})
            return final, self.tool_calls_log

        except Exception as e:
            logger.error(f"Groq agent error: {e}", exc_info=True)
            self.tool_calls_log.append({
                "tool": "groq_error",
                "status": f"Groq API Error: {str(e)[:120]}",
                "result_summary": "Error occurred during generation",
            })
            error_msg = "The AI service is temporarily unavailable. Please try again."
            self.messages.append({"role": "assistant", "content": error_msg})
            return error_msg, self.tool_calls_log

    # ── Google Gemini Integration ──────────────────────────────────────────────

    def _chat_google(self, user_message: str) -> tuple[str, list[dict]]:
        """Execute chat turn using Google GenAI SDK with native thought signature preservation."""
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=GOOGLE_API_KEY)
            gemini_tools = self._convert_tools_to_gemini()

            config = types.GenerateContentConfig(
                tools=gemini_tools,
                temperature=0.1,
                system_instruction=SYSTEM_PROMPT,
            )

            user_part = types.Part.from_text(text=user_message)
            self.gemini_contents.append(types.Content(role="user", parts=[user_part]))
            self.messages.append({"role": "user", "content": user_message})

            max_iterations = 10
            for _ in range(max_iterations):
                response = client.models.generate_content(
                    model=GOOGLE_MODEL,
                    contents=self.gemini_contents,
                    config=config,
                )

                if not response.candidates or not response.candidates[0].content:
                    final = "I encountered an issue generating a response. Please try again."
                    self.messages.append({"role": "assistant", "content": final})
                    return final, self.tool_calls_log

                candidate = response.candidates[0]
                model_content = candidate.content

                # Preserves all native thought_signatures and internal parts
                self.gemini_contents.append(model_content)

                function_call_parts = [
                    p for p in model_content.parts if getattr(p, "function_call", None) is not None
                ]

                if function_call_parts:
                    tool_response_parts = []
                    for part in function_call_parts:
                        fc = part.function_call
                        func_name = fc.name
                        func_args = dict(fc.args) if fc.args else {}

                        tool_result = self._execute_tool_by_name(func_name, func_args)

                        resp_part = types.Part.from_function_response(
                            name=func_name,
                            response=tool_result,
                        )
                        tool_response_parts.append(resp_part)

                    self.gemini_contents.append(
                        types.Content(role="user", parts=tool_response_parts)
                    )
                    continue
                else:
                    text_parts = []
                    for p in model_content.parts:
                        is_thought = getattr(p, "thought", False)
                        if p.text and not is_thought:
                            text_parts.append(p.text)

                    raw_text = "".join(text_parts).strip()
                    if not raw_text and getattr(response, "text", None):
                        raw_text = response.text.strip()

                    final_text = clean_response_text(raw_text)
                    if not final_text:
                        final_text = "I have completed the requested operation."

                    self.messages.append({"role": "assistant", "content": final_text})
                    return final_text, self.tool_calls_log

            final = "Reached maximum tool execution iterations."
            self.messages.append({"role": "assistant", "content": final})
            return final, self.tool_calls_log

        except Exception as e:
            logger.error(f"Gemini agent error: {e}", exc_info=True)
            self.tool_calls_log.append({
                "tool": "gemini_error",
                "status": f"Gemini API Error: {str(e)[:120]}",
                "result_summary": "Error occurred during generation",
            })
            error_msg = "The AI service is temporarily unavailable. Please try again."
            self.messages.append({"role": "assistant", "content": error_msg})
            return error_msg, self.tool_calls_log

    # ── OpenAI Integration ─────────────────────────────────────────────────────

    def _chat_openai(self, user_message: str) -> tuple[str, list[dict]]:
        """Execute chat turn using OpenAI API."""
        try:
            from openai import OpenAI
            client = OpenAI(api_key=OPENAI_API_KEY)

            self.messages.append({"role": "user", "content": user_message})

            max_iterations = 10
            for _ in range(max_iterations):
                clean_messages = self._prepare_messages_openai()

                response = client.chat.completions.create(
                    model=OPENAI_MODEL,
                    messages=clean_messages,
                    tools=TOOL_DEFINITIONS,
                    tool_choice="auto",
                    temperature=0.1,
                )

                choice = response.choices[0]
                message = choice.message

                if message.tool_calls:
                    self.messages.append({
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                }
                            }
                            for tc in message.tool_calls
                        ],
                    })

                    for tc in message.tool_calls:
                        func_name = tc.function.name
                        try:
                            func_args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                        except json.JSONDecodeError:
                            func_args = {}

                        result = self._execute_tool_by_name(func_name, func_args)
                        self.messages.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": func_name,
                            "content": json.dumps(result, default=str),
                        })
                    continue
                else:
                    raw_content = message.content or ""
                    final_content = clean_response_text(raw_content)
                    self.messages.append({"role": "assistant", "content": final_content})
                    return final_content, self.tool_calls_log

            final = "Reached maximum tool execution iterations."
            self.messages.append({"role": "assistant", "content": final})
            return final, self.tool_calls_log

        except Exception as e:
            logger.error(f"OpenAI agent error: {e}", exc_info=True)
            self.tool_calls_log.append({
                "tool": "openai_error",
                "status": f"OpenAI API Error: {str(e)[:120]}",
                "result_summary": "Error occurred during generation",
            })
            error_msg = "The AI service is temporarily unavailable. Please try again."
            self.messages.append({"role": "assistant", "content": error_msg})
            return error_msg, self.tool_calls_log

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _prepare_messages_openai(self) -> list[dict]:
        """Prepare clean messages for OpenAI / Groq format."""
        clean = []
        for msg in self.messages:
            if msg["role"] == "system":
                clean.append({"role": "system", "content": msg["content"]})
            elif msg["role"] == "user":
                clean.append({"role": "user", "content": msg["content"]})
            elif msg["role"] == "assistant":
                entry = {"role": "assistant", "content": msg.get("content", "")}
                if "tool_calls" in msg:
                    entry["tool_calls"] = msg["tool_calls"]
                clean.append(entry)
            elif msg["role"] == "tool":
                clean.append({
                    "role": "tool",
                    "tool_call_id": msg["tool_call_id"],
                    "content": msg["content"],
                })
        return clean

    def _convert_tools_to_gemini(self) -> list[dict]:
        """Convert standard tool definitions to Gemini function_declarations format."""
        declarations = []
        for tool in TOOL_DEFINITIONS:
            func = tool["function"]
            declarations.append({
                "name": func["name"],
                "description": func["description"],
                "parameters": func["parameters"],
            })
        return [{"function_declarations": declarations}]

    def _execute_tool_by_name(self, name: str, args: dict) -> dict:
        """Execute tool by name with arguments and log activity for UI."""
        status_map = {
            "search_documents": f"Searching documents: \"{args.get('query', '')[:45]}\"...",
            "query_operational_data": self._describe_data_op(args),
            "create_escalation": f"Proposing escalation for ticket {args.get('ticket_id', '')}...",
            "create_follow_up": f"Proposing follow-up task for ticket {args.get('related_ticket_id', '')}...",
        }
        status = status_map.get(name, f"Executing {name}...")

        log_entry = {"tool": name, "status": status, "args": args}
        self.tool_calls_log.append(log_entry)

        try:
            if name == "search_documents":
                result = search_documents(
                    vector_store=self.vector_store,
                    query=args.get("query", ""),
                    session=self.session,
                    doc_type=args.get("doc_type"),
                    customer_account=args.get("customer_account"),
                    include_deprecated=args.get("include_deprecated", False),
                )
            elif name == "query_operational_data":
                result = query_operational_data(
                    store=self.data_store,
                    session=self.session,
                    operation=args.get("operation", ""),
                    **{k: v for k, v in args.items() if k != "operation"},
                )
            elif name == "create_escalation":
                result = create_escalation(
                    action_store=self.action_store,
                    session=self.session,
                    **args,
                )
            elif name == "create_follow_up":
                result = create_follow_up(
                    action_store=self.action_store,
                    session=self.session,
                    **args,
                )
            else:
                result = {"error": f"Unknown tool: {name}"}

            log_entry["result_summary"] = self._summarize_result(result)
            return result

        except Exception as e:
            error_result = {"error": f"Tool execution failed: {str(e)}"}
            log_entry["result_summary"] = f"Error: {str(e)[:100]}"
            return error_result

    def _describe_data_op(self, args: dict) -> str:
        """Create human-readable description of a data operation."""
        op = args.get("operation", "")
        descriptions = {
            "lookup_account": f"Looking up account {args.get('account_id', args.get('account_name', ''))}...",
            "lookup_order": f"Looking up order {args.get('order_id', '')}...",
            "lookup_ticket": f"Looking up ticket {args.get('ticket_id', '')}...",
            "get_orders_for_account": f"Fetching orders for {args.get('account_id', '')}...",
            "get_tickets_for_account": f"Fetching tickets for {args.get('account_id', '')}...",
            "get_open_tickets": "Fetching open tickets...",
            "calculate_cancellation": f"Calculating cancellation fee for {args.get('order_id', '')}...",
            "calculate_service_credit": f"Calculating service credit for {args.get('order_id', '')}...",
            "calculate_sla": f"Calculating SLA status for {args.get('ticket_id', '')}...",
        }
        return descriptions.get(op, f"Querying operational data ({op})...")

    def _summarize_result(self, result: dict) -> str:
        """Create concise summary of tool output for UI logging."""
        if "error" in result:
            return f"Error: {result['error'][:80]}"
        if "results" in result:
            count = result.get('result_count', len(result['results']))
            top_file = result['results'][0].get('source_file', '') if count > 0 else ''
            return f"Retrieved {count} document(s) [Top: {top_file}]"
        if "account" in result and "order" not in result and "ticket" not in result:
            return f"Account: {result['account'].get('account_name', 'N/A')} ({result['account'].get('account_id', '')})"
        if "order" in result:
            acc_name = result.get('account', {}).get('account_name', '')
            return f"Order: {result['order'].get('order_id', 'N/A')} [{result['order'].get('status', '')}] | Customer: {acc_name}"
        if "ticket" in result:
            acc_name = result.get('account', {}).get('account_name', '')
            return f"Ticket: {result['ticket'].get('ticket_id', 'N/A')} [{result['ticket'].get('status', '')}] | Customer: {acc_name}"
        if "eligible" in result:
            return f"Eligible: {result['eligible']} | {result.get('reason', '')[:65]}"
        if "breached" in result:
            return f"SLA {'BREACHED' if result['breached'] else 'OK'} ({result.get('severity', '')}) | Elapsed: {result.get('elapsed_minutes', 0):.0f}m"
        if "action_id" in result:
            return f"Action proposed: {result.get('action_id', '')} [Pending Confirmation]"
        return str(result)[:80]
