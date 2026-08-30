"""Action confirmation system for state-changing operations.

Implements a two-phase commit pattern:
1. Propose action → get confirmation token
2. Confirm with token → execute action

No action executes without explicit confirmation.
Duplicate confirmations are safely rejected.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

from app.core.config import REFERENCE_TIME


class ActionType(str, Enum):
    ESCALATION = "escalation"
    TICKET_UPDATE = "ticket_update"
    FOLLOW_UP = "follow_up"
    SERVICE_CREDIT = "service_credit"


class ActionStatus(str, Enum):
    PENDING = "pending"         # Proposed, awaiting confirmation
    CONFIRMED = "confirmed"     # User confirmed, executed
    CANCELLED = "cancelled"     # User cancelled
    EXPIRED = "expired"         # Confirmation window expired


@dataclass
class ProposedAction:
    """A proposed state-changing action awaiting confirmation."""
    action_id: str
    action_type: ActionType
    summary: str
    details: dict
    proposed_by: str  # user_id
    proposed_at: datetime
    status: ActionStatus = ActionStatus.PENDING
    expires_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    result: Optional[dict] = None

    def to_display_dict(self) -> dict:
        """Format for UI display."""
        return {
            "action_id": self.action_id,
            "action_type": self.action_type.value,
            "summary": self.summary,
            "details": self.details,
            "status": self.status.value,
            "proposed_by": self.proposed_by,
        }


class ActionStore:
    """Manages proposed actions and their confirmation lifecycle.

    Thread-safe is NOT required for this single-process demo.
    """

    # Confirmation window: 5 minutes
    CONFIRMATION_TIMEOUT = timedelta(minutes=5)

    def __init__(self):
        self._actions: dict[str, ProposedAction] = {}
        self._executed_actions: list[dict] = []  # Audit log

    def propose_action(
        self,
        action_type: ActionType,
        summary: str,
        details: dict,
        user_id: str,
    ) -> ProposedAction:
        """Create a proposed action and return it for confirmation.

        The action is NOT executed until confirm_action() is called.
        """
        action_id = str(uuid.uuid4())[:8]
        now = datetime.now(REFERENCE_TIME.tzinfo)

        action = ProposedAction(
            action_id=action_id,
            action_type=action_type,
            summary=summary,
            details=details,
            proposed_by=user_id,
            proposed_at=now,
            expires_at=now + self.CONFIRMATION_TIMEOUT,
        )

        self._actions[action_id] = action
        return action

    def confirm_action(self, action_id: str, user_id: str) -> dict:
        """Confirm and execute a proposed action.

        Returns:
            dict with "success" bool and result or error message.
        """
        action = self._actions.get(action_id)

        if action is None:
            return {
                "success": False,
                "error": f"Action {action_id} not found.",
            }

        # Check for duplicate confirmation
        if action.status == ActionStatus.CONFIRMED:
            return {
                "success": False,
                "error": f"Action {action_id} has already been executed. "
                         f"Duplicate confirmation rejected.",
                "original_result": action.result,
            }

        # Check for cancellation
        if action.status == ActionStatus.CANCELLED:
            return {
                "success": False,
                "error": f"Action {action_id} was cancelled.",
            }

        # Check for expiration
        now = datetime.now(REFERENCE_TIME.tzinfo)
        if action.expires_at and now > action.expires_at:
            action.status = ActionStatus.EXPIRED
            return {
                "success": False,
                "error": f"Action {action_id} has expired. Please propose a new action.",
            }

        # Execute the action
        action.status = ActionStatus.CONFIRMED
        action.confirmed_at = now

        result = self._execute_action(action)
        action.result = result

        # Audit log
        self._executed_actions.append({
            "action_id": action.action_id,
            "action_type": action.action_type.value,
            "summary": action.summary,
            "details": action.details,
            "proposed_by": action.proposed_by,
            "confirmed_at": str(action.confirmed_at),
            "result": result,
        })

        return {
            "success": True,
            "action_id": action_id,
            "result": result,
        }

    def cancel_action(self, action_id: str) -> dict:
        """Cancel a proposed action."""
        action = self._actions.get(action_id)

        if action is None:
            return {"success": False, "error": f"Action {action_id} not found."}

        if action.status != ActionStatus.PENDING:
            return {
                "success": False,
                "error": f"Cannot cancel action {action_id} — status is {action.status.value}.",
            }

        action.status = ActionStatus.CANCELLED
        return {
            "success": True,
            "message": f"Action {action_id} cancelled. No changes were made.",
        }

    def get_action(self, action_id: str) -> Optional[ProposedAction]:
        """Get a proposed action by ID."""
        return self._actions.get(action_id)

    def get_pending_actions(self, user_id: Optional[str] = None) -> list[ProposedAction]:
        """Get all pending actions, optionally filtered by user."""
        pending = [
            a for a in self._actions.values()
            if a.status == ActionStatus.PENDING
        ]
        if user_id:
            pending = [a for a in pending if a.proposed_by == user_id]
        return pending

    def get_executed_actions(self) -> list[dict]:
        """Get the audit log of executed actions."""
        return list(self._executed_actions)

    def _execute_action(self, action: ProposedAction) -> dict:
        """Execute the actual action (mocked for this assessment).

        In production, this would call actual APIs/databases.
        """
        if action.action_type == ActionType.ESCALATION:
            return {
                "status": "created",
                "message": f"Escalation created for {action.details.get('ticket_id', 'N/A')}",
                "escalation_id": f"ESC-{action.action_id}",
                "priority": action.details.get("priority", "High"),
                "assigned_to": action.details.get("target_team", "Support Operations"),
                "reason": action.details.get("reason", ""),
            }

        if action.action_type == ActionType.TICKET_UPDATE:
            return {
                "status": "updated",
                "message": f"Ticket {action.details.get('ticket_id', 'N/A')} updated",
                "changes": action.details.get("updates", {}),
            }

        if action.action_type == ActionType.FOLLOW_UP:
            return {
                "status": "created",
                "message": f"Follow-up task created",
                "task_id": f"TASK-{action.action_id}",
                "related_ticket": action.details.get("related_ticket_id", ""),
                "description": action.details.get("description", ""),
            }

        if action.action_type == ActionType.SERVICE_CREDIT:
            return {
                "status": "applied",
                "message": f"Service credit applied",
                "credit_id": f"CR-{action.action_id}",
                "amount": action.details.get("amount", 0),
                "account_id": action.details.get("account_id", ""),
            }

        return {"status": "unknown", "message": f"Unknown action type: {action.action_type}"}
