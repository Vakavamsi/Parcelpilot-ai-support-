"""Tool 3: State-changing actions with confirmation.

Creates escalations, ticket updates, and follow-up tasks.
ALL actions require explicit user confirmation before execution.
"""

from __future__ import annotations

from typing import Optional

from app.actions.confirmation import ActionStore, ActionType
from app.auth.models import (
    UserSession, check_account_access, check_action_permission,
    AuthorizationError,
)


def create_escalation(
    action_store: ActionStore,
    session: UserSession,
    ticket_id: str,
    account_id: str,
    reason: str,
    priority: str = "High",
    target_team: str = "Support Operations",
    notes: str = "",
) -> dict:
    """Propose an escalation — does NOT execute until confirmed.

    Returns a proposed action with confirmation details.
    """
    try:
        check_account_access(session, account_id)
        check_action_permission(session, "escalation", {"account_id": account_id})
    except AuthorizationError as e:
        return {"error": str(e), "authorized": False}

    action = action_store.propose_action(
        action_type=ActionType.ESCALATION,
        summary=f"Escalate ticket {ticket_id}: {reason}",
        details={
            "ticket_id": ticket_id,
            "account_id": account_id,
            "reason": reason,
            "priority": priority,
            "target_team": target_team,
            "notes": notes,
            "proposed_by": session.name,
        },
        user_id=session.user_id,
    )

    return {
        "status": "pending_confirmation",
        "action_id": action.action_id,
        "message": "Escalation proposed. Awaiting user confirmation.",
        "proposed_action": action.to_display_dict(),
    }


def create_follow_up(
    action_store: ActionStore,
    session: UserSession,
    related_ticket_id: str,
    account_id: str,
    description: str,
    due_date: str = "",
) -> dict:
    """Propose a follow-up task — does NOT execute until confirmed."""
    try:
        check_account_access(session, account_id)
        check_action_permission(session, "follow_up", {"account_id": account_id})
    except AuthorizationError as e:
        return {"error": str(e), "authorized": False}

    action = action_store.propose_action(
        action_type=ActionType.FOLLOW_UP,
        summary=f"Follow-up for {related_ticket_id}: {description[:80]}",
        details={
            "related_ticket_id": related_ticket_id,
            "account_id": account_id,
            "description": description,
            "due_date": due_date,
            "proposed_by": session.name,
        },
        user_id=session.user_id,
    )

    return {
        "status": "pending_confirmation",
        "action_id": action.action_id,
        "message": "Follow-up task proposed. Awaiting user confirmation.",
        "proposed_action": action.to_display_dict(),
    }


def update_ticket(
    action_store: ActionStore,
    session: UserSession,
    ticket_id: str,
    account_id: str,
    updates: dict,
) -> dict:
    """Propose a ticket update — does NOT execute until confirmed."""
    try:
        check_account_access(session, account_id)
        check_action_permission(session, "ticket_update", {"account_id": account_id})
    except AuthorizationError as e:
        return {"error": str(e), "authorized": False}

    action = action_store.propose_action(
        action_type=ActionType.TICKET_UPDATE,
        summary=f"Update ticket {ticket_id}",
        details={
            "ticket_id": ticket_id,
            "account_id": account_id,
            "updates": updates,
            "proposed_by": session.name,
        },
        user_id=session.user_id,
    )

    return {
        "status": "pending_confirmation",
        "action_id": action.action_id,
        "message": "Ticket update proposed. Awaiting user confirmation.",
        "proposed_action": action.to_display_dict(),
    }


def confirm_action(action_store: ActionStore, action_id: str, user_id: str) -> dict:
    """Confirm and execute a proposed action."""
    return action_store.confirm_action(action_id, user_id)


def cancel_action(action_store: ActionStore, action_id: str) -> dict:
    """Cancel a proposed action."""
    return action_store.cancel_action(action_id)
