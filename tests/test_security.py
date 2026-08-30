"""Tests for the authorization layer."""

import pytest

from app.auth.models import (
    Role, UserSession, AuthorizationError, MOCK_USERS,
    check_account_access, check_ticket_access,
    filter_authorized_accounts, check_action_permission,
    is_security_sensitive,
)


@pytest.fixture
def agent_rohit():
    return MOCK_USERS["rohit"]


@pytest.fixture
def agent_maya():
    return MOCK_USERS["maya"]


@pytest.fixture
def manager():
    return MOCK_USERS["priya"]


@pytest.fixture
def admin():
    return MOCK_USERS["admin"]


class TestAccountAccess:
    def test_agent_can_access_assigned_account(self, agent_rohit):
        # Rohit is assigned ACCT-001, ACCT-003, ACCT-004
        check_account_access(agent_rohit, "ACCT-001")  # Should not raise

    def test_agent_cannot_access_unassigned_account(self, agent_rohit):
        # Rohit is NOT assigned ACCT-002
        with pytest.raises(AuthorizationError, match="Access denied"):
            check_account_access(agent_rohit, "ACCT-002")

    def test_maya_cannot_access_acct003(self, agent_maya):
        # Maya is assigned ACCT-001 and ACCT-002 only
        with pytest.raises(AuthorizationError):
            check_account_access(agent_maya, "ACCT-003")

    def test_manager_can_access_any_account(self, manager):
        check_account_access(manager, "ACCT-001")
        check_account_access(manager, "ACCT-002")
        check_account_access(manager, "ACCT-003")
        check_account_access(manager, "ACCT-004")

    def test_admin_can_access_any_account(self, admin):
        check_account_access(admin, "ACCT-001")
        check_account_access(admin, "ACCT-999")  # Even non-existent


class TestTicketAccess:
    def test_security_ticket_blocked_for_agent(self, agent_rohit):
        security_ticket = {
            "ticket_id": "TKT-505",
            "account_id": "ACCT-004",  # Rohit has ACCT-004 access
            "subject": "Possible API key exposure",
            "description": "API key posted publicly",
        }
        with pytest.raises(AuthorizationError, match="security-sensitive"):
            check_ticket_access(agent_rohit, security_ticket)

    def test_security_ticket_allowed_for_admin(self, admin):
        security_ticket = {
            "ticket_id": "TKT-505",
            "account_id": "ACCT-004",
            "subject": "Possible API key exposure",
            "description": "API key posted publicly",
        }
        check_ticket_access(admin, security_ticket)  # Should not raise

    def test_normal_ticket_allowed_for_assigned_agent(self, agent_rohit):
        normal_ticket = {
            "ticket_id": "TKT-501",
            "account_id": "ACCT-001",
            "subject": "All shipment creation is failing",
            "description": "HTTP 500 errors",
        }
        check_ticket_access(agent_rohit, normal_ticket)  # Should not raise

    def test_ticket_blocked_for_wrong_account(self, agent_rohit):
        ticket = {
            "ticket_id": "TKT-502",
            "account_id": "ACCT-002",
            "subject": "Bulk upload fails",
            "description": "CSV upload issue",
        }
        with pytest.raises(AuthorizationError, match="Access denied"):
            check_ticket_access(agent_rohit, ticket)


class TestSecurityDetection:
    def test_detects_api_key_exposure(self):
        ticket = {
            "subject": "Possible API key exposure",
            "description": "Key was posted",
        }
        assert is_security_sensitive(ticket) is True

    def test_normal_ticket_not_sensitive(self):
        ticket = {
            "subject": "Bulk upload fails",
            "description": "CSV file issue",
        }
        assert is_security_sensitive(ticket) is False

    def test_credential_in_description(self):
        ticket = {
            "subject": "Login issue",
            "description": "Credential was compromised",
        }
        assert is_security_sensitive(ticket) is True


class TestFilterAccounts:
    def test_agent_filtered(self, agent_rohit):
        result = filter_authorized_accounts(
            agent_rohit,
            ["ACCT-001", "ACCT-002", "ACCT-003", "ACCT-004"],
        )
        assert "ACCT-001" in result
        assert "ACCT-002" not in result
        assert "ACCT-003" in result

    def test_manager_gets_all(self, manager):
        result = filter_authorized_accounts(
            manager,
            ["ACCT-001", "ACCT-002", "ACCT-003", "ACCT-004"],
        )
        assert len(result) == 4


class TestActionPermission:
    def test_agent_can_propose_escalation(self, agent_rohit):
        check_action_permission(
            agent_rohit, "escalation", {"account_id": "ACCT-001"}
        )  # Should not raise

    def test_agent_cannot_escalate_unassigned_account(self, agent_rohit):
        with pytest.raises(AuthorizationError):
            check_action_permission(
                agent_rohit, "escalation", {"account_id": "ACCT-002"}
            )

    def test_agent_cannot_approve_high_credit(self, agent_rohit):
        with pytest.raises(AuthorizationError, match="support_manager"):
            check_action_permission(agent_rohit, "approve_credit")

    def test_manager_can_approve_high_credit(self, manager):
        check_action_permission(manager, "approve_credit")  # Should not raise


class TestRoleProperties:
    def test_agent_properties(self, agent_rohit):
        assert not agent_rohit.can_access_all_accounts
        assert not agent_rohit.can_approve_high_value_credits
        assert not agent_rohit.can_access_security_tickets
        assert not agent_rohit.can_view_all_customer_agreements

    def test_manager_properties(self, manager):
        assert manager.can_access_all_accounts
        assert manager.can_approve_high_value_credits
        assert not manager.can_access_security_tickets

    def test_admin_properties(self, admin):
        assert admin.can_access_all_accounts
        assert admin.can_approve_high_value_credits
        assert admin.can_access_security_tickets
        assert admin.can_view_all_customer_agreements
