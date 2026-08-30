"""Tests for the ParcelPilot data layer."""

import pytest
from datetime import datetime, timezone, timedelta

from app.data.loader import DataStore
from app.core.config import REFERENCE_TIME, IST


@pytest.fixture
def store():
    """Create a DataStore from the real supplied workbook."""
    return DataStore()


class TestAccountLookup:
    def test_get_existing_account(self, store):
        acct = store.get_account("ACCT-001")
        assert acct is not None
        assert acct["account_name"] == "Northstar Logistics"
        assert acct["plan"] == "Enterprise"
        assert acct["status"] == "active"

    def test_get_nonexistent_account(self, store):
        assert store.get_account("ACCT-999") is None

    def test_find_account_by_name(self, store):
        acct = store.find_account_by_name("Northstar")
        assert acct is not None
        assert acct["account_id"] == "ACCT-001"

    def test_find_account_by_name_case_insensitive(self, store):
        acct = store.find_account_by_name("lumenworks")
        assert acct is not None
        assert acct["account_id"] == "ACCT-002"

    def test_find_nonexistent_account_by_name(self, store):
        assert store.find_account_by_name("NonexistentCorp") is None

    def test_list_accounts(self, store):
        accounts = store.list_accounts()
        assert len(accounts) >= 4  # At least the 4 in the dataset

    def test_account_has_contract_file(self, store):
        acct = store.get_account("ACCT-001")
        assert acct["contract_file"] is not None
        assert "Northstar" in acct["contract_file"]

    def test_account_without_contract(self, store):
        acct = store.get_account("ACCT-003")
        assert acct["contract_file"] is None


class TestOrderLookup:
    def test_get_existing_order(self, store):
        order = store.get_order("ORD-1001")
        assert order is not None
        assert order["account_id"] == "ACCT-001"
        assert order["status"] == "BOOKED"

    def test_get_nonexistent_order(self, store):
        assert store.get_order("ORD-9999") is None

    def test_get_orders_for_account(self, store):
        orders = store.get_orders_for_account("ACCT-001")
        assert len(orders) == 2  # ORD-1001 and ORD-1002
        order_ids = [o["order_id"] for o in orders]
        assert "ORD-1001" in order_ids
        assert "ORD-1002" in order_ids

    def test_get_orders_for_account_no_orders(self, store):
        # No account has zero orders in our dataset, but test an invalid account
        orders = store.get_orders_for_account("ACCT-999")
        assert orders == []

    def test_order_has_carrier_info(self, store):
        order = store.get_order("ORD-1001")
        assert order["carrier"] == "SwiftShip"

    def test_order_delivered(self, store):
        order = store.get_order("ORD-4001")
        assert order["status"] == "DELIVERED"


class TestTicketLookup:
    def test_get_existing_ticket(self, store):
        ticket = store.get_ticket("TKT-501")
        assert ticket is not None
        assert ticket["account_id"] == "ACCT-001"
        assert ticket["status"] == "open"

    def test_get_nonexistent_ticket(self, store):
        assert store.get_ticket("TKT-999") is None

    def test_get_tickets_for_account(self, store):
        tickets = store.get_tickets_for_account("ACCT-001")
        assert len(tickets) >= 2  # TKT-501, TKT-504, TKT-450

    def test_get_open_tickets(self, store):
        open_tickets = store.get_open_tickets()
        assert all(t["status"] == "open" for t in open_tickets)
        assert len(open_tickets) >= 5

    def test_historical_resolution_flagged(self, store):
        ticket = store.get_ticket("TKT-450")
        assert ticket is not None
        assert ticket.get("historical_resolution") is not None
        assert "_historical_warning" in ticket


class TestCancellationEligibility:
    def test_booked_order_northstar(self, store):
        """ORD-1001: BOOKED, Northstar, 2hrs since booking.
        Default SOP says INR 250 fee after 30 min.
        But we flag to check customer agreement.
        """
        result = store.calculate_cancellation_eligibility("ORD-1001")
        assert result["eligible"] is True
        assert result["order_status"] == "BOOKED"
        # Default calculation says fee applies (>30 min)
        assert result["fee_inr"] == 250
        assert result.get("check_customer_agreement") is True

    def test_picked_up_order_cannot_cancel(self, store):
        """ORD-1002: PICKED_UP — cannot cancel."""
        result = store.calculate_cancellation_eligibility("ORD-1002")
        assert result["eligible"] is False
        assert "return-to-origin" in result["reason"].lower()

    def test_booked_within_30_min(self, store):
        """ORD-3001: BOOKED, cancelled 15 min after booking — no fee."""
        result = store.calculate_cancellation_eligibility("ORD-3001")
        assert result["eligible"] is True
        assert result["fee_inr"] == 0

    def test_delivered_cannot_cancel(self, store):
        """ORD-4001: DELIVERED — cannot cancel."""
        result = store.calculate_cancellation_eligibility("ORD-4001")
        assert result["eligible"] is False

    def test_nonexistent_order(self, store):
        result = store.calculate_cancellation_eligibility("ORD-9999")
        assert result["eligible"] is False
        assert "not found" in result["error"].lower()


class TestServiceCreditEligibility:
    def test_carrier_fault_late_pickup(self, store):
        """ORD-2002: Carrier fault, pickup >4.5 hrs late.
        Default: eligible (>2 hrs), credit = min(500, 10% of 2400) = 240.
        """
        result = store.calculate_service_credit_eligibility("ORD-2002")
        assert result["eligible"] is True
        assert result["default_credit_inr"] == 240.0
        assert result["carrier_fault"] is True
        assert result["customer_fault"] is False
        assert result.get("check_customer_agreement") is True

    def test_no_carrier_fault(self, store):
        """ORD-1001: Carrier NOT at fault — no credit."""
        result = store.calculate_service_credit_eligibility("ORD-1001")
        assert result["eligible"] is False

    def test_nonexistent_order(self, store):
        result = store.calculate_service_credit_eligibility("ORD-9999")
        assert result["eligible"] is False


class TestSLACalculation:
    def test_p1_enterprise_sla(self, store):
        """TKT-501: P1 for Enterprise (Northstar).
        Default P1 Enterprise: 30 min.
        Created at 10:30, ref time 11:00 → 30 min elapsed → breached at exactly 30 min.
        """
        result = store.calculate_sla_status("TKT-501")
        assert result["severity"] == "P1"
        assert result["default_sla_minutes"] == 30
        assert result["breached"] is True  # 30 min elapsed == 30 min target, boundary

    def test_p1_security_incident(self, store):
        """TKT-505: P1 security incident for Enterprise (Axis Labs).
        Created 08:30, ref 11:00 → 150 min elapsed, 30 min target → breached.
        """
        result = store.calculate_sla_status("TKT-505")
        assert result["severity"] == "P1"
        assert result["breached"] is True
        assert result["breach_minutes"] > 100

    def test_nonexistent_ticket(self, store):
        result = store.calculate_sla_status("TKT-999")
        assert "error" in result


class TestReferenceTime:
    def test_reference_time_is_correct(self):
        assert REFERENCE_TIME == datetime(2026, 8, 16, 11, 0, 0, tzinfo=IST)
        assert REFERENCE_TIME.utcoffset() == timedelta(hours=5, minutes=30)
