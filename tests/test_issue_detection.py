"""Tests for proactive issue detection."""

import pytest
from app.data.loader import DataStore
from app.auth.models import MOCK_USERS
from app.tools.issue_detection import detect_issues


@pytest.fixture
def store():
    return DataStore()


@pytest.fixture
def manager():
    return MOCK_USERS["priya"]


@pytest.fixture
def agent_rohit():
    return MOCK_USERS["rohit"]


@pytest.fixture
def agent_maya():
    return MOCK_USERS["maya"]


class TestIssueDetection:
    def test_detect_issues_as_manager(self, store, manager):
        report = detect_issues(store, manager)
        assert "detected_issues" in report
        assert report["total_count"] > 0
        assert report["critical_count"] >= 1
        assert report["high_count"] >= 1

        types = [i["type"] for i in report["detected_issues"]]
        assert "SLA_BREACH" in types
        assert "KNOWN_ISSUE_CORRELATION" in types
        assert "CARRIER_PATTERN" in types

    def test_detect_sla_breaches(self, store, manager):
        report = detect_issues(store, manager)
        sla_breaches = [i for i in report["detected_issues"] if i["type"] == "SLA_BREACH"]
        breached_ticket_ids = [i["ticket_id"] for i in sla_breaches]

        # TKT-501 (P1, 30m elapsed) and TKT-505 (P1, 150m elapsed) are breached
        assert "TKT-501" in breached_ticket_ids
        assert "TKT-505" in breached_ticket_ids

    def test_detect_known_issue_correlation(self, store, manager):
        report = detect_issues(store, manager)
        ki_issues = [i for i in report["detected_issues"] if i["type"] == "KNOWN_ISSUE_CORRELATION"]
        assert len(ki_issues) > 0

        ki_ids = [i["known_issue"] for i in ki_issues]
        assert "KI-208" in ki_ids or "KI-211" in ki_ids

    def test_detect_carrier_fault_pattern(self, store, manager):
        report = detect_issues(store, manager)
        carrier_issues = [i for i in report["detected_issues"] if i["type"] == "CARRIER_PATTERN"]
        assert len(carrier_issues) > 0
        carriers = [i["carrier"] for i in carrier_issues]
        assert "RoadRunner" in carriers

    def test_rohit_scoped_detection(self, store, agent_rohit):
        """Rohit only has access to ACCT-001, ACCT-003, ACCT-004."""
        report = detect_issues(store, agent_rohit)
        for issue in report["detected_issues"]:
            if "account_id" in issue:
                assert issue["account_id"] in agent_rohit.assigned_accounts
            if "ticket_id" in issue:
                ticket = store.get_ticket(issue["ticket_id"])
                if ticket:
                    assert ticket["account_id"] in agent_rohit.assigned_accounts

    def test_maya_scoped_detection(self, store, agent_maya):
        """Maya only has access to ACCT-001, ACCT-002."""
        report = detect_issues(store, agent_maya)
        for issue in report["detected_issues"]:
            if "account_id" in issue:
                assert issue["account_id"] in agent_maya.assigned_accounts
