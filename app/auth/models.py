"""Authorization models and access control for ParcelPilot.

Enforced at the tool/data layer — independent of LLM instructions.
A confused or malicious LLM cannot bypass these checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Role(str, Enum):
    """User roles with increasing access levels."""
    SUPPORT_AGENT = "support_agent"
    SUPPORT_MANAGER = "support_manager"
    OPERATIONS_ADMIN = "operations_admin"


@dataclass
class UserSession:
    """Represents an authenticated user session.

    Attributes:
        user_id: Unique identifier for the user.
        name: Display name.
        role: Access role.
        assigned_accounts: Account IDs this user can access (for support_agent).
            Empty list means no account-specific restrictions (manager/admin).
    """
    user_id: str
    name: str
    role: Role
    assigned_accounts: list[str] = field(default_factory=list)

    @property
    def can_access_all_accounts(self) -> bool:
        """Managers and admins can access all accounts."""
        return self.role in (Role.SUPPORT_MANAGER, Role.OPERATIONS_ADMIN)

    @property
    def can_approve_high_value_credits(self) -> bool:
        """Only managers and admins can approve credits > INR 1000."""
        return self.role in (Role.SUPPORT_MANAGER, Role.OPERATIONS_ADMIN)

    @property
    def can_access_security_tickets(self) -> bool:
        """Only operations admins can access security-sensitive tickets."""
        return self.role == Role.OPERATIONS_ADMIN

    @property
    def can_view_all_customer_agreements(self) -> bool:
        """Only managers and admins can view any customer agreement."""
        return self.role in (Role.SUPPORT_MANAGER, Role.OPERATIONS_ADMIN)


# ── Predefined mock users for demonstration ─────────────────────────────────

MOCK_USERS: dict[str, UserSession] = {
    "rohit": UserSession(
        user_id="rohit",
        name="Rohit (Support Agent)",
        role=Role.SUPPORT_AGENT,
        assigned_accounts=["ACCT-001", "ACCT-003", "ACCT-004"],
    ),
    "maya": UserSession(
        user_id="maya",
        name="Maya (Support Agent)",
        role=Role.SUPPORT_AGENT,
        assigned_accounts=["ACCT-001", "ACCT-002"],
    ),
    "priya": UserSession(
        user_id="priya",
        name="Priya Mehta (Support Manager)",
        role=Role.SUPPORT_MANAGER,
        assigned_accounts=[],  # Can access all
    ),
    "admin": UserSession(
        user_id="admin",
        name="Ops Admin",
        role=Role.OPERATIONS_ADMIN,
        assigned_accounts=[],  # Can access all
    ),
}


# ── Security-sensitive ticket detection ──────────────────────────────────────

SECURITY_KEYWORDS = [
    "api key", "credential", "password", "token", "secret",
    "security incident", "exposure", "breach", "vulnerability",
]


def is_security_sensitive(ticket: dict) -> bool:
    """Determine if a ticket contains security-sensitive information."""
    text = (
        (ticket.get("subject") or "") + " " +
        (ticket.get("description") or "")
    ).lower()
    return any(kw in text for kw in SECURITY_KEYWORDS)


# ── Authorization checks ────────────────────────────────────────────────────

class AuthorizationError(Exception):
    """Raised when an access check fails."""
    pass


def check_account_access(session: UserSession, account_id: str) -> None:
    """Verify the user can access a specific account.

    Raises AuthorizationError if access is denied.
    """
    if session.can_access_all_accounts:
        return  # Managers and admins can access everything

    if account_id not in session.assigned_accounts:
        raise AuthorizationError(
            f"Access denied: user '{session.name}' (role: {session.role.value}) "
            f"is not authorized to access account {account_id}. "
            f"Authorized accounts: {session.assigned_accounts}"
        )


def check_ticket_access(session: UserSession, ticket: dict) -> None:
    """Verify the user can access a specific ticket.

    Enforces both account access and security-sensitivity checks.
    """
    account_id = ticket.get("account_id")
    if account_id:
        check_account_access(session, account_id)

    if is_security_sensitive(ticket) and not session.can_access_security_tickets:
        raise AuthorizationError(
            f"Access denied: ticket {ticket.get('ticket_id')} contains "
            f"security-sensitive information. Only operations_admin role can access this. "
            f"Your role: {session.role.value}"
        )


def filter_authorized_accounts(
    session: UserSession, account_ids: list[str]
) -> list[str]:
    """Filter a list of account IDs to only those the user can access."""
    if session.can_access_all_accounts:
        return account_ids
    return [aid for aid in account_ids if aid in session.assigned_accounts]


def check_action_permission(
    session: UserSession,
    action_type: str,
    details: Optional[dict] = None,
) -> None:
    """Check if the user has permission to perform a specific action.

    Raises AuthorizationError if not permitted.
    """
    # All roles can propose escalations and follow-ups
    if action_type in ("escalation", "follow_up", "ticket_update"):
        # But check account access for the target
        if details and details.get("account_id"):
            check_account_access(session, details["account_id"])
        return

    # High-value credit approval requires manager+
    if action_type == "approve_credit":
        if not session.can_approve_high_value_credits:
            raise AuthorizationError(
                f"Access denied: approving credits > INR 1000 requires "
                f"support_manager or operations_admin role. "
                f"Your role: {session.role.value}"
            )
        return
