"""Tests for agent orchestrator, multi-turn tool calling, and response sanitization."""

import pytest
from unittest.mock import MagicMock, patch
from app.data.loader import DataStore
from app.retrieval.vector_store import DocumentVectorStore
from app.actions.confirmation import ActionStore
from app.auth.models import MOCK_USERS
from app.agent.orchestrator import AgentOrchestrator, TOOL_DEFINITIONS, SYSTEM_PROMPT, clean_response_text


@pytest.fixture(scope="module")
def data_store():
    return DataStore()


@pytest.fixture(scope="module")
def vector_store():
    return DocumentVectorStore()


@pytest.fixture
def action_store():
    return ActionStore()


@pytest.fixture
def manager_session():
    return MOCK_USERS["priya"]


class TestAgentOrchestratorUnit:
    def test_orchestrator_initialization(self, data_store, vector_store, action_store, manager_session):
        orchestrator = AgentOrchestrator(
            data_store=data_store,
            vector_store=vector_store,
            action_store=action_store,
            session=manager_session,
        )
        assert orchestrator.data_store is not None
        assert orchestrator.vector_store is not None
        assert orchestrator.session == manager_session
        assert len(orchestrator.messages) == 1
        assert orchestrator.messages[0]["role"] == "system"

    def test_tool_definitions_valid(self):
        assert len(TOOL_DEFINITIONS) >= 3
        tool_names = [t["function"]["name"] for t in TOOL_DEFINITIONS]
        assert "search_documents" in tool_names
        assert "query_operational_data" in tool_names
        assert "create_escalation" in tool_names
        assert "create_follow_up" in tool_names

    def test_execute_tool_lookup_order(self, data_store, vector_store, action_store, manager_session):
        orchestrator = AgentOrchestrator(
            data_store=data_store,
            vector_store=vector_store,
            action_store=action_store,
            session=manager_session,
        )
        res = orchestrator._execute_tool_by_name("query_operational_data", {"operation": "lookup_order", "order_id": "ORD-1001"})
        assert "order" in res
        assert res["order"]["order_id"] == "ORD-1001"
        assert len(orchestrator.tool_calls_log) == 1

    def test_execute_tool_search_documents(self, data_store, vector_store, action_store, manager_session):
        orchestrator = AgentOrchestrator(
            data_store=data_store,
            vector_store=vector_store,
            action_store=action_store,
            session=manager_session,
        )
        res = orchestrator._execute_tool_by_name("search_documents", {"query": "Northstar cancellation fee", "customer_account": "ACCT-001"})
        assert "results" in res
        assert len(res["results"]) > 0

    def test_execute_tool_create_escalation(self, data_store, vector_store, action_store, manager_session):
        orchestrator = AgentOrchestrator(
            data_store=data_store,
            vector_store=vector_store,
            action_store=action_store,
            session=manager_session,
        )
        res = orchestrator._execute_tool_by_name("create_escalation", {
            "ticket_id": "TKT-501",
            "account_id": "ACCT-001",
            "reason": "SLA breached",
            "priority": "Critical"
        })
        assert res["status"] == "pending_confirmation"
        assert "action_id" in res


class TestResponseSanitization:
    def test_clean_response_text_removes_think_tags(self):
        raw = "<think>Let me calculate 10 + 15 = 25 minutes</think>### ANSWER\nNorthstar can cancel without fee."
        cleaned = clean_response_text(raw)
        assert "<think>" not in cleaned
        assert "</think>" not in cleaned
        assert "Let me calculate" not in cleaned
        assert "### ANSWER" in cleaned

    def test_clean_response_text_removes_localhost_urls(self):
        raw = "See chart [svg](http://localhost:8501/media/abc.svg) for details."
        cleaned = clean_response_text(raw)
        assert "http://localhost" not in cleaned


class TestGeminiMultiTurnStructure:
    def test_gemini_content_conversion(self, data_store, vector_store, action_store, manager_session):
        from google.genai import types
        orchestrator = AgentOrchestrator(
            data_store=data_store,
            vector_store=vector_store,
            action_store=action_store,
            session=manager_session,
        )
        decls = orchestrator._convert_tools_to_gemini()
        assert len(decls) == 1
        assert "function_declarations" in decls[0]
        assert len(decls[0]["function_declarations"]) >= 3

        # Test tool response Part creation
        tool_part = types.Part.from_function_response(
            name="query_operational_data",
            response={"order": {"order_id": "ORD-1001", "status": "BOOKED"}}
        )
        content = types.Content(role="user", parts=[tool_part])
        assert content.role == "user"
        assert content.parts[0].function_response.name == "query_operational_data"
