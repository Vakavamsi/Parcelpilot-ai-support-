"""Tests for data lookup tool with authorization enforcement."""

import pytest

from app.data.loader import DataStore
from app.tools.data_lookup import query_operational_data
from app.auth.models import MOCK_USERS


@pytest.fixture
def store():
    return DataStore()


@pytest.fixture
def rohit():
    """Support agent with access to ACCT-001, ACCT-003, ACCT-004."""
    return MOCK_USERS["rohit"]


@pytest.fixture
def maya():
    """Support agent with access to ACCT-001, ACCT-002."""
    return MOCK_USERS["maya"]


@pytest.fixture
def manager():
    return MOCK_USERS["priya"]


@pytest.fixture
def admin():
    return MOCK_USERS["admin"]


class TestAuthorizedAccess:
    def test_lookup_authorized_account(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_account", account_id="ACCT-001")
        assert "account" in result
        assert result["account"]["account_name"] == "Northstar Logistics"

    def test_lookup_authorized_order(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_order", order_id="ORD-1001")
        assert "order" in result
        assert result["order"]["order_id"] == "ORD-1001"

    def test_lookup_authorized_ticket(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_ticket", ticket_id="TKT-501")
        assert "ticket" in result

    def test_manager_sees_all_accounts(self, store, manager):
        result = query_operational_data(store, manager, "lookup_account", account_id="ACCT-002")
        assert "account" in result


class TestUnauthorizedAccess:
    def test_agent_blocked_from_other_account(self, store, rohit):
        """Rohit cannot access ACCT-002."""
        result = query_operational_data(store, rohit, "lookup_account", account_id="ACCT-002")
        assert "error" in result
        assert result.get("authorized") is False

    def test_agent_blocked_from_other_account_order(self, store, rohit):
        """Rohit cannot access orders from ACCT-002."""
        result = query_operational_data(store, rohit, "lookup_order", order_id="ORD-2001")
        assert "error" in result

    def test_agent_blocked_from_other_account_tickets(self, store, rohit):
        """Rohit cannot access ACCT-002 tickets."""
        result = query_operational_data(store, rohit, "get_tickets_for_account", account_id="ACCT-002")
        assert "error" in result

    def test_security_ticket_blocked_for_agent(self, store, rohit):
        """TKT-505 is security-sensitive — blocked for non-admin even with account access."""
        result = query_operational_data(store, rohit, "lookup_ticket", ticket_id="TKT-505")
        assert "error" in result
        assert result.get("authorized") is False

    def test_security_ticket_allowed_for_admin(self, store, admin):
        """Admin CAN access security tickets."""
        result = query_operational_data(store, admin, "lookup_ticket", ticket_id="TKT-505")
        assert "ticket" in result


class TestCalculations:
    def test_cancellation_eligibility(self, store, rohit):
        result = query_operational_data(store, rohit, "calculate_cancellation", order_id="ORD-1001")
        assert result["eligible"] is True
        assert "note" in result

    def test_service_credit_eligibility(self, store, maya):
        result = query_operational_data(store, maya, "calculate_service_credit", order_id="ORD-2002")
        assert result["eligible"] is True
        assert result["default_credit_inr"] == 240.0

    def test_sla_status(self, store, rohit):
        result = query_operational_data(store, rohit, "calculate_sla", ticket_id="TKT-501")
        assert result["severity"] == "P1"
        assert result["breached"] is True

    def test_calculation_blocked_for_unauthorized(self, store, rohit):
        """Cannot calculate on unauthorized account's data."""
        result = query_operational_data(store, rohit, "calculate_cancellation", order_id="ORD-2001")
        assert "error" in result


class TestErrorHandling:
    def test_invalid_order_id(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_order", order_id="ORD-9999")
        assert "error" in result

    def test_invalid_ticket_id(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_ticket", ticket_id="TKT-999")
        assert "error" in result

    def test_unknown_operation(self, store, rohit):
        result = query_operational_data(store, rohit, "invalid_op")
        assert "error" in result

    def test_missing_required_param(self, store, rohit):
        result = query_operational_data(store, rohit, "lookup_order")
        assert "error" in result


class TestOpenTickets:
    def test_open_tickets_filtered_by_access(self, store, rohit):
        """Rohit should only see open tickets for his assigned accounts."""
        result = query_operational_data(store, rohit, "get_open_tickets")
        assert "tickets" in result
        for t in result["tickets"]:
            assert t["account_id"] in ["ACCT-001", "ACCT-003", "ACCT-004"]

    def test_manager_sees_all_open_tickets(self, store, manager):
        result = query_operational_data(store, manager, "get_open_tickets")
        assert result["count"] >= 5
