"""ParcelPilot AI — Support Intelligence Console.

Enterprise-grade conversational interface combining a modern AI assistant
with an operational support console:
- Distinct ParcelPilot visual identity (clean, minimal, executive typography)
- Contextual Operator profile & role switching
- Clean empty state with high-value assessment prompt cards
- Collapsible Investigation Timeline (no raw debug traces)
- Safe Two-Phase Action Confirmation Cards
- Zero localhost/SVG/raw markup artifacts
"""

import streamlit as st
import json
import logging
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import (
    REFERENCE_TIME, LLM_PROVIDER,
    GOOGLE_MODEL, OPENAI_MODEL, GROQ_MODEL,
)
from app.data.loader import DataStore
from app.auth.models import MOCK_USERS, UserSession, Role
from app.actions.confirmation import ActionStore

logger = logging.getLogger(__name__)

# ── Shared Cached Resources ──────────────────────────────────────────────────

@st.cache_resource
def get_data_store():
    """Load and cache Excel operational data store."""
    return DataStore()


@st.cache_resource
def get_vector_store():
    """Load and cache ChromaDB vector store."""
    from app.retrieval.vector_store import DocumentVectorStore
    return DocumentVectorStore()


def get_action_store():
    """Retrieve or initialize ActionStore in session state."""
    if "action_store" not in st.session_state:
        st.session_state.action_store = ActionStore()
    return st.session_state.action_store


def get_orchestrator(session: UserSession):
    """Retrieve or initialize AgentOrchestrator for active user session."""
    from app.agent.orchestrator import AgentOrchestrator

    key = f"orchestrator_{session.user_id}"
    if key not in st.session_state:
        st.session_state[key] = AgentOrchestrator(
            data_store=get_data_store(),
            vector_store=get_vector_store(),
            action_store=get_action_store(),
            session=session,
        )
    st.session_state[key].session = session
    return st.session_state[key]


def render_action_card(action_info: dict, current_user: UserSession):
    """Render interactive two-phase confirmation card."""
    action_id = action_info.get("action_id", "")
    action = get_action_store().get_action(action_id)

    if action is None:
        return

    status = action.status.value

    if status == "pending":
        st.markdown(f"""
        <div class="action-box">
            <div style="font-size: 0.72rem; font-weight: 700; letter-spacing: 0.05em; color: #2563eb; text-transform: uppercase; margin-bottom: 0.35rem;">
                ACTION REQUIRES CONFIRMATION
            </div>
            <div style="font-size: 1rem; font-weight: 600; margin-bottom: 0.5rem;">
                {action.summary}
            </div>
            <div style="font-size: 0.85rem; color: #64748b; margin-bottom: 0.75rem;">
                Please review the action details below before proceeding:
            </div>
        </div>
        """, unsafe_allow_html=True)

        for k, v in action.details.items():
            if k not in ("proposed_by", "updates"):
                st.markdown(f"- **{k.replace('_', ' ').title()}:** `{v}`")

        c1, c2, _ = st.columns([1.3, 1.3, 3])
        with c1:
            if st.button("Confirm Action", key=f"act_conf_{action_id}", type="primary", use_container_width=True):
                result = get_action_store().confirm_action(action_id, current_user.user_id)
                if result.get("success"):
                    st.success(f"Action executed successfully (Record ID: `{action_id}`).")
                else:
                    st.error(f"Execution error: {result.get('error')}")
                st.rerun()
        with c2:
            if st.button("Cancel", key=f"act_canc_{action_id}", use_container_width=True):
                get_action_store().cancel_action(action_id)
                st.info("Action cancelled. No changes were made.")
                st.rerun()

    elif status == "confirmed":
        st.success(f"✓ **Action Confirmed & Executed:** {action.summary} (ID: `{action.action_id}`)")
    elif status == "cancelled":
        st.info(f"🚫 **Action Cancelled:** {action.summary} (No changes made)")


def main():
    """Main UI render function called on every Streamlit execution."""
    # Set page configuration if not already configured
    try:
        st.set_page_config(
            page_title="ParcelPilot AI — Support Intelligence",
            page_icon="📦",
            layout="wide",
            initial_sidebar_state="expanded",
        )
    except Exception:
        pass  # Already set by entrypoint

    # ── Custom CSS ───────────────────────────────────────────────────────────
    st.markdown("""
    <style>
        .main .block-container {
            padding-top: 1.5rem;
            padding-bottom: 3.5rem;
            max-width: 900px;
        }
        h1, h2, h3, h4, h5, h6 {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            letter-spacing: -0.015em;
            font-weight: 600;
        }
        .pilot-brand {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            padding-bottom: 0.75rem;
            margin-bottom: 1.25rem;
            border-bottom: 1px solid rgba(148, 163, 184, 0.2);
        }
        .pilot-logo {
            width: 32px;
            height: 32px;
            background: linear-gradient(135deg, #2563eb, #1d4ed8);
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            color: #ffffff;
            font-weight: 800;
            font-size: 1.1rem;
            box-shadow: 0 2px 4px rgba(37, 99, 235, 0.2);
        }
        .pilot-title {
            font-size: 1.25rem;
            font-weight: 700;
            margin: 0;
            line-height: 1.2;
        }
        .pilot-subtitle {
            font-size: 0.8rem;
            color: #64748b;
            margin: 0;
            font-weight: 500;
        }
        .hero-container {
            text-align: center;
            padding: 2.5rem 1rem 1.5rem 1rem;
            margin-bottom: 1.5rem;
        }
        .hero-title {
            font-size: 1.75rem;
            font-weight: 700;
            margin-bottom: 0.4rem;
        }
        .hero-subtitle {
            font-size: 0.95rem;
            color: #64748b;
            max-width: 580px;
            margin: 0 auto 1.75rem auto;
            line-height: 1.5;
        }
        .sidebar-card {
            background-color: rgba(148, 163, 184, 0.08);
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 8px;
            padding: 0.75rem 0.9rem;
            margin-bottom: 0.75rem;
        }
        .sidebar-label {
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #64748b;
            font-weight: 600;
            margin-bottom: 0.2rem;
        }
        .sidebar-value {
            font-size: 0.88rem;
            font-weight: 600;
            margin-bottom: 0.25rem;
        }
        .investigation-step {
            padding: 0.4rem 0.65rem;
            margin-bottom: 0.35rem;
            border-radius: 6px;
            font-size: 0.82rem;
            background-color: rgba(100, 116, 139, 0.06);
            border: 1px solid rgba(100, 116, 139, 0.12);
            display: flex;
            flex-direction: column;
            gap: 0.15rem;
        }
        .step-header {
            font-weight: 600;
            display: flex;
            align-items: center;
            gap: 0.35rem;
        }
        .step-detail {
            color: #64748b;
            font-size: 0.78rem;
            margin-left: 1.25rem;
        }
        .action-box {
            border-radius: 8px;
            border: 1px solid #bfdbfe;
            border-left: 5px solid #2563eb;
            background-color: #f8fafc;
            padding: 1rem 1.25rem;
            margin: 1rem 0;
        }
        @media (prefers-color-scheme: dark) {
            .action-box {
                border: 1px solid #1e3a8a;
                border-left: 5px solid #3b82f6;
                background-color: #0f172a;
            }
        }
    </style>
    """, unsafe_allow_html=True)

    # ── Sidebar ──────────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown("""
        <div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">
            <div style="width: 24px; height: 24px; background: #2563eb; border-radius: 6px; display: flex; align-items: center; justify-content: center; color: white; font-weight: bold; font-size: 0.85rem;">P</div>
            <span style="font-size: 1.1rem; font-weight: 700;">ParcelPilot AI</span>
        </div>
        <div style="font-size: 0.78rem; color: #64748b; margin-bottom: 1.25rem; font-weight: 500;">Support Intelligence</div>
        """, unsafe_allow_html=True)

        if st.button("＋ New conversation", use_container_width=True, type="primary"):
            for k in list(st.session_state.keys()):
                if k.startswith("orchestrator_"):
                    del st.session_state[k]
            st.session_state.messages = []
            st.session_state.action_store = ActionStore()
            st.rerun()

        st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

        st.markdown("<div class='sidebar-label'>Current operator</div>", unsafe_allow_html=True)
        user_options = {
            "priya": "Priya Mehta (Support Manager)",
            "rohit": "Rohit (Support Agent - ACCT-001/003/004)",
            "maya": "Maya (Support Agent - ACCT-001/002)",
            "admin": "Ops Admin (Global + Security)",
        }
        selected_user_id = st.selectbox(
            "Operator Session",
            options=list(user_options.keys()),
            format_func=lambda x: user_options[x],
            key="operator_selector",
            label_visibility="collapsed",
        )
        current_user = MOCK_USERS[selected_user_id]

        role_titles = {
            Role.SUPPORT_AGENT: "Support Agent",
            Role.SUPPORT_MANAGER: "Support Manager",
            Role.OPERATIONS_ADMIN: "Operations Admin",
        }

        st.markdown(f"""
        <div class="sidebar-card">
            <div class="sidebar-label">Operator</div>
            <div class="sidebar-value">{current_user.name}</div>
            <div class="sidebar-label" style="margin-top: 0.4rem;">Role</div>
            <div class="sidebar-value">{role_titles[current_user.role]}</div>
            <div class="sidebar-label" style="margin-top: 0.4rem;">Provider</div>
            <div class="sidebar-value">GROQ</div>
            <div class="sidebar-label" style="margin-top: 0.4rem;">Snapshot</div>
            <div class="sidebar-value" style="font-size: 0.8rem; color: #64748b;">16 Aug 2026 · 11:00 IST</div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("<div class='sidebar-label' style='margin-top: 1rem;'>Recent conversations</div>", unsafe_allow_html=True)
        recent_topics = [
            ("TKT-501 SLA status", "What's the SLA status for TKT-501?"),
            ("ORD-1001 cancellation", "Can Northstar cancel ORD-1001 without a cancellation fee? Explain why."),
            ("Current cancellation policy", "What is the current cancellation policy?"),
            ("LumenWorks service credit", "Is LumenWorks eligible for a service credit on ORD-2002?"),
            ("Known issues overview", "What known issues are currently being tracked?"),
        ]
        for label, prompt_text in recent_topics:
            if st.button(label, key=f"rec_{hash(label)}", use_container_width=True):
                st.session_state.pending_query = prompt_text
                st.rerun()

    # ── Main Header ──────────────────────────────────────────────────────────
    st.markdown("""
    <div class="pilot-brand">
        <div class="pilot-logo">P</div>
        <div>
            <h1 class="pilot-title">ParcelPilot AI</h1>
            <p class="pilot-subtitle">Support Intelligence & Operations Console</p>
        </div>
    </div>
    """, unsafe_allow_html=True)

    if "messages" not in st.session_state:
        st.session_state.messages = []

    # ── Empty State / Welcome Screen ─────────────────────────────────────────
    if not st.session_state.messages and "pending_query" not in st.session_state:
        st.markdown("""
        <div class="hero-container">
            <div class="hero-title">How can I help with your support operations?</div>
            <div class="hero-subtitle">
                Ask about orders, tickets, SLAs, policies, agreements, service credits, or operational issues.
            </div>
        </div>
        """, unsafe_allow_html=True)

        starter_prompts = [
            ("What is the SLA status for TKT-501?", "Check SLA compliance, overdue time, and applicable customer agreement."),
            ("Can Northstar cancel ORD-1001 without a cancellation fee?", "Verify cancellation fee eligibility under Northstar's signed agreement."),
            ("What is the current cancellation policy?", "Review governing rules from Cancellation and Service Credit SOP v4."),
            ("Are there any tickets at risk of breaching SLA?", "Audit open operational tickets against priority response targets."),
            ("Is this customer eligible for a service credit?", "Evaluate late pickup carrier fault rules for LumenWorks (ORD-2002)."),
            ("Are there any recurring operational issues?", "Analyze recurring issues and product guides for known bugs (KI-208, KI-211)."),
        ]

        c1, c2 = st.columns(2)
        for i, (q_text, q_desc) in enumerate(starter_prompts):
            col = c1 if i % 2 == 0 else c2
            with col:
                if st.button(f"**{q_text}**\n\n_{q_desc}_", key=f"start_{i}", use_container_width=True):
                    st.session_state.pending_query = q_text
                    st.rerun()

    # ── Render Conversation Stream ───────────────────────────────────────────
    for msg in st.session_state.messages:
        role = msg["role"]
        avatar = "👤" if role == "user" else "📦"

        with st.chat_message(role, avatar=avatar):
            if role == "assistant" and msg.get("tool_log"):
                tool_steps = msg["tool_log"]
                with st.expander(f"🔍 **Investigation · {len(tool_steps)} steps**", expanded=False):
                    for step in tool_steps:
                        tool = step.get("tool", "")
                        status = step.get("status", "")
                        summary = step.get("result_summary", "")

                        icon = "✓"
                        cat = "Operational data" if "query" in tool else "Document search" if "search" in tool else "Action proposal" if "escalat" in tool else "Decision"
                        st.markdown(f"""
                        <div class="investigation-step">
                            <div class="step-header">
                                <span>{icon}</span> <strong>{cat}</strong> — <span style="font-weight: 400; color: #475569;">{status}</span>
                            </div>
                            <div class="step-detail">↳ {summary}</div>
                        </div>
                        """, unsafe_allow_html=True)

            st.markdown(msg["content"])

            if role == "assistant" and msg.get("pending_actions"):
                for act in msg["pending_actions"]:
                    render_action_card(act, current_user)

    # ── Chat Input & Execution ───────────────────────────────────────────────
    user_input = None
    if "pending_query" in st.session_state:
        user_input = st.session_state.pending_query
        del st.session_state.pending_query

    chat_msg = st.chat_input("Ask ParcelPilot anything...")
    if chat_msg:
        user_input = chat_msg

    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})
        with st.chat_message("user", avatar="👤"):
            st.markdown(user_input)

        with st.chat_message("assistant", avatar="📦"):
            with st.spinner("Analyzing operational data & consulting authoritative sources..."):
                try:
                    orchestrator = get_orchestrator(current_user)
                    response_text, tool_log = orchestrator.chat(user_input)

                    if tool_log:
                        with st.expander(f"🔍 **Investigation · {len(tool_log)} steps**", expanded=True):
                            for step in tool_log:
                                tool = step.get("tool", "")
                                status = step.get("status", "")
                                summary = step.get("result_summary", "")

                                icon = "✓"
                                cat = "Operational data" if "query" in tool else "Document search" if "search" in tool else "Action proposal" if "escalat" in tool else "Decision"
                                st.markdown(f"""
                                <div class="investigation-step">
                                    <div class="step-header">
                                        <span>{icon}</span> <strong>{cat}</strong> — <span style="font-weight: 400; color: #475569;">{status}</span>
                                    </div>
                                    <div class="step-detail">↳ {summary}</div>
                                </div>
                                """, unsafe_allow_html=True)

                    st.markdown(response_text)

                    pending_actions = []
                    action_store = get_action_store()
                    for action in action_store.get_pending_actions(current_user.user_id):
                        pending_actions.append({"action_id": action.action_id})
                        render_action_card({"action_id": action.action_id}, current_user)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": response_text,
                        "tool_log": tool_log,
                        "pending_actions": pending_actions,
                    })

                except Exception as e:
                    err_msg = "I encountered an error communicating with the support service. Please try again."
                    st.error(err_msg)
                    logger.error(f"Console UI error: {e}", exc_info=True)
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": err_msg,
                    })


if __name__ == "__main__":
    main()
