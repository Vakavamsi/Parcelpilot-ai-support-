"""Tests for action confirmation system and action tools."""

import pytest

from app.actions.confirmation import ActionStore, ActionType, ActionStatus
from app.tools.actions import (
    create_escalation, create_follow_up, confirm_action, cancel_action,
)
from app.auth.models import MOCK_USERS


@pytest.fixture
def action_store():
    return ActionStore()


@pytest.fixture
def agent_session():
    return MOCK_USERS["rohit"]


@pytest.fixture
def manager_session():
    return MOCK_USERS["priya"]


class TestActionProposal:
    def test_propose_escalation(self, action_store, agent_session):
        result = create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="SLA breach",
            priority="Critical",
        )
        assert result["status"] == "pending_confirmation"
        assert "action_id" in result
        assert result["proposed_action"]["action_type"] == "escalation"

    def test_propose_follow_up(self, action_store, agent_session):
        result = create_follow_up(
            action_store=action_store,
            session=agent_session,
            related_ticket_id="TKT-501",
            account_id="ACCT-001",
            description="Follow up with customer",
        )
        assert result["status"] == "pending_confirmation"

    def test_propose_blocked_for_unauthorized_account(self, action_store, agent_session):
        # Rohit doesn't have access to ACCT-002
        result = create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-502",
            account_id="ACCT-002",
            reason="Test",
            priority="High",
        )
        assert "error" in result
        assert result.get("authorized") is False


class TestConfirmation:
    def test_confirm_executes_action(self, action_store, agent_session):
        # Propose
        result = create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="SLA breach",
            priority="Critical",
        )
        action_id = result["action_id"]

        # Confirm
        confirm_result = confirm_action(action_store, action_id, agent_session.user_id)
        assert confirm_result["success"] is True
        assert confirm_result["result"]["status"] == "created"

    def test_cancel_prevents_execution(self, action_store, agent_session):
        result = create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="Test",
            priority="High",
        )
        action_id = result["action_id"]

        # Cancel
        cancel_result = cancel_action(action_store, action_id)
        assert cancel_result["success"] is True

        # Try to confirm after cancel
        confirm_result = confirm_action(action_store, action_id, agent_session.user_id)
        assert confirm_result["success"] is False

    def test_duplicate_confirmation_rejected(self, action_store, agent_session):
        result = create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="Test",
            priority="High",
        )
        action_id = result["action_id"]

        # First confirm
        r1 = confirm_action(action_store, action_id, agent_session.user_id)
        assert r1["success"] is True

        # Duplicate confirm
        r2 = confirm_action(action_store, action_id, agent_session.user_id)
        assert r2["success"] is False
        assert "already been executed" in r2["error"]

    def test_no_confirmation_means_no_mutation(self, action_store, agent_session):
        """Action proposed but never confirmed should not appear in executed list."""
        create_escalation(
            action_store=action_store,
            session=agent_session,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="Test",
            priority="High",
        )
        # Don't confirm
        executed = action_store.get_executed_actions()
        assert len(executed) == 0

    def test_nonexistent_action_id(self, action_store):
        result = confirm_action(action_store, "nonexistent", "rohit")
        assert result["success"] is False
        assert "not found" in result["error"]


class TestActionStore:
    def test_get_pending_actions(self, action_store):
        action_store.propose_action(
            ActionType.ESCALATION, "Test 1", {"ticket_id": "T1"}, "rohit"
        )
        action_store.propose_action(
            ActionType.FOLLOW_UP, "Test 2", {"ticket_id": "T2"}, "maya"
        )

        # All pending
        all_pending = action_store.get_pending_actions()
        assert len(all_pending) == 2

        # Filter by user
        rohit_pending = action_store.get_pending_actions("rohit")
        assert len(rohit_pending) == 1

    def test_executed_actions_audit_log(self, action_store):
        action = action_store.propose_action(
            ActionType.ESCALATION, "Test", {"ticket_id": "T1"}, "rohit"
        )
        action_store.confirm_action(action.action_id, "rohit")

        log = action_store.get_executed_actions()
        assert len(log) == 1
        assert log[0]["action_type"] == "escalation"
