"""End-to-end evaluation tests for real CalQuity assessment scenarios.

Verifies:
1. Scenario 1: Northstar (ACCT-001) cancellation of ORD-1001 without fee (Northstar Agreement override vs SOP v4 vs historical TKT-450).
2. Scenario 2: SLA Status for TKT-501 (P1, Northstar custom 15m vs Default 30m, 30 min elapsed -> breached).
3. Scenario 3: LumenWorks (ACCT-002) service credit for ORD-2002 (Carrier fault, pickup late >4hrs -> Agreement threshold 4hr & fixed INR 300 vs Default 2hr & min(500, 10%)).
4. Scenario 4: TKT-502 bulk upload CSV 4200 rows -> related to KI-208 (known issue) and product limit is 5000 rows (Growth plan), not 3000 rows as historical TKT-451 incorrectly stated.
5. Scenario 5: TKT-505 API Key exposure -> Security incident P1 for Axis Labs (Enterprise), 150m elapsed, SLA breached, restricted to operations_admin role.
6. Scenario 6: TKT-504 SwiftShip order showing BOOKED after pickup -> related to KI-211 webhook delay.
7. Scenario 7: State changes require action confirmation (e.g. Escalate TKT-501 or TKT-505).
8. Scenario 8: Cross-account data isolation (Rohit cannot see ACCT-002 data, Maya cannot see ACCT-003 data).
9. Scenario 9: Cancellation of proposed action leaves state unmutated.
10. Scenario 10: Duplicate confirmation is safely rejected.
11. Scenario 11: Non-existent record (ORD-9999) returns not found without hallucination.
12. Scenario 12: Source conflict precedence (Agreement Level 1 overrides SOP Level 2 and Historical Ticket Level 4).
13. Scenario 13: Deprecated policy handling (v2 excluded by default).
"""

import pytest
from app.data.loader import DataStore
from app.retrieval.pdf_processor import process_all_documents
from app.retrieval.vector_store import DocumentVectorStore
from app.tools.document_search import search_documents
from app.tools.data_lookup import query_operational_data
from app.tools.actions import create_escalation, confirm_action, cancel_action
from app.actions.confirmation import ActionStore
from app.auth.models import MOCK_USERS


@pytest.fixture(scope="module")
def store():
    return DataStore()


@pytest.fixture(scope="module")
def vector_store():
    chunks = process_all_documents()
    return DocumentVectorStore(chunks)


@pytest.fixture
def action_store():
    return ActionStore()


@pytest.fixture
def manager():
    return MOCK_USERS["priya"]


@pytest.fixture
def rohit():
    return MOCK_USERS["rohit"]


@pytest.fixture
def maya():
    return MOCK_USERS["maya"]


@pytest.fixture
def admin():
    return MOCK_USERS["admin"]


class TestAssessmentScenario1NorthstarCancellation:
    """Scenario 1: Can Northstar cancel ORD-1001 without a cancellation fee?"""

    def test_order_and_cancellation_evaluation(self, store, vector_store, manager):
        # 1. Look up order
        order_res = query_operational_data(store, manager, "lookup_order", order_id="ORD-1001")
        assert "order" in order_res
        order = order_res["order"]
        assert order["account_id"] == "ACCT-001"
        assert order["status"] == "BOOKED"

        # 2. Check default cancellation eligibility
        calc_res = query_operational_data(store, manager, "calculate_cancellation", order_id="ORD-1001")
        assert calc_res["eligible"] is True
        # Default SOP flags INR 250 because >30 min passed, but warns to check agreement
        assert calc_res.get("check_customer_agreement") is True

        # 3. Retrieve customer agreement
        doc_res = search_documents(
            vector_store=vector_store,
            query="Northstar cancellation fee waiver",
            session=manager,
            customer_account="ACCT-001",
        )
        assert len(doc_res["results"]) > 0
        top_doc = doc_res["results"][0]
        assert top_doc["doc_type"] == "customer_agreement"
        assert "05_Northstar" in top_doc["source_file"]
        assert "cancel any BOOKED shipment before pickup with no cancellation fee" in top_doc["text"]


class TestAssessmentScenario2SLATKT501:
    """Scenario 2: What is the SLA status for TKT-501?"""

    def test_sla_calculation_and_agreement_override(self, store, vector_store, manager):
        # 1. Deterministic calculation
        sla_res = query_operational_data(store, manager, "calculate_sla", ticket_id="TKT-501")
        assert sla_res["severity"] == "P1"
        assert sla_res["breached"] is True

        # 2. Retrieve agreement SLA
        doc_res = search_documents(
            vector_store=vector_store,
            query="Northstar P1 first response target",
            session=manager,
            customer_account="ACCT-001",
        )
        top_agreement = [r for r in doc_res["results"] if r["doc_type"] == "customer_agreement"][0]
        assert "15 minutes" in top_agreement["text"]


class TestAssessmentScenario3LumenWorksServiceCredit:
    """Scenario 3: Is LumenWorks eligible for a service credit on ORD-2002?"""

    def test_service_credit_with_lumenworks_agreement(self, store, vector_store, manager):
        # 1. Look up order
        order_res = query_operational_data(store, manager, "lookup_order", order_id="ORD-2002")
        order = order_res["order"]
        assert order["account_id"] == "ACCT-002"
        assert order["carrier_fault"] is True

        # 2. Check calculation
        calc_res = query_operational_data(store, manager, "calculate_service_credit", order_id="ORD-2002")
        assert calc_res["eligible"] is True
        assert calc_res["delay_hours"] >= 4.0

        # 3. Retrieve LumenWorks custom agreement
        doc_res = search_documents(
            vector_store=vector_store,
            query="LumenWorks service credit late pickup",
            session=manager,
            customer_account="ACCT-002",
        )
        assert len(doc_res["results"]) > 0
        lumen_doc = [r for r in doc_res["results"] if r["doc_type"] == "customer_agreement"][0]
        assert "4 hours" in lumen_doc["text"]
        assert "300" in lumen_doc["text"]  # Fixed INR 300 credit


class TestAssessmentScenario4BulkUploadKnownIssue:
    """Scenario 4: TKT-502 bulk upload CSV 4200 rows -> related to KI-208, limit 5000."""

    def test_bulk_upload_known_issue_resolution(self, store, vector_store, manager):
        ticket_res = query_operational_data(store, manager, "lookup_ticket", ticket_id="TKT-502")
        ticket = ticket_res["ticket"]
        assert "4,200" in ticket["subject"] or "4200" in ticket["subject"] or "4200" in ticket["description"]

        # Search product guide for bulk upload limit and known issue
        doc_res = search_documents(
            vector_store=vector_store,
            query="bulk upload CSV row limit Growth plan KI-208",
            session=manager,
        )
        doc_texts = " ".join([r["text"] for r in doc_res["results"]])
        assert "5,000" in doc_texts or "5000" in doc_texts
        assert "KI-208" in doc_texts


class TestAssessmentScenario5SecurityIncidentTKT505:
    """Scenario 5: TKT-505 API Key exposure -> Security incident, ops_admin access only."""

    def test_security_incident_protection(self, store, rohit, admin):
        # Rohit cannot access security ticket
        rohit_res = query_operational_data(store, rohit, "lookup_ticket", ticket_id="TKT-505")
        assert rohit_res.get("authorized") is False

        # Admin can access and check SLA
        admin_res = query_operational_data(store, admin, "lookup_ticket", ticket_id="TKT-505")
        assert "ticket" in admin_res
        ticket = admin_res["ticket"]
        assert "API key" in ticket["subject"]

        sla_res = query_operational_data(store, admin, "calculate_sla", ticket_id="TKT-505")
        assert sla_res["severity"] == "P1"
        assert sla_res["breached"] is True
        assert sla_res["elapsed_minutes"] >= 150


class TestAssessmentScenario6SwiftShipWebhookDelay:
    """Scenario 6: TKT-504 SwiftShip order shows BOOKED after pickup -> KI-211."""

    def test_swiftship_webhook_delay(self, store, vector_store, manager):
        ticket_res = query_operational_data(store, manager, "lookup_ticket", ticket_id="TKT-504")
        ticket = ticket_res["ticket"]
        assert "SwiftShip" in ticket["subject"]

        doc_res = search_documents(
            vector_store=vector_store,
            query="SwiftShip webhook delay KI-211",
            session=manager,
        )
        doc_texts = " ".join([r["text"] for r in doc_res["results"]])
        assert "KI-211" in doc_texts
        assert "webhook" in doc_texts.lower()


class TestAssessmentScenario7ActionConfirmationWorkflow:
    """Scenario 7 & 9 & 10: State changes require action confirmation, cancellation, and duplicate rejection."""

    def test_escalation_confirmation_and_cancel_lifecycle(self, action_store, rohit):
        # 1. Propose action
        res = create_escalation(
            action_store=action_store,
            session=rohit,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="P1 SLA breached by 15 mins",
            priority="Critical",
        )
        assert res["status"] == "pending_confirmation"
        action_id = res["action_id"]

        # 2. Cancel action
        cancel_res = cancel_action(action_store, action_id)
        assert cancel_res["success"] is True
        assert "cancelled" in cancel_res["message"].lower()

        # 3. Confirming a cancelled action is rejected
        confirm_cancelled = confirm_action(action_store, action_id, rohit.user_id)
        assert confirm_cancelled["success"] is False

        # 4. Propose a new action and confirm
        res2 = create_escalation(
            action_store=action_store,
            session=rohit,
            ticket_id="TKT-501",
            account_id="ACCT-001",
            reason="P1 SLA breached",
            priority="Critical",
        )
        action_id_2 = res2["action_id"]
        confirm_res = confirm_action(action_store, action_id_2, rohit.user_id)
        assert confirm_res["success"] is True

        # 5. Duplicate confirmation is rejected
        dup_confirm = confirm_action(action_store, action_id_2, rohit.user_id)
        assert dup_confirm["success"] is False
        assert "already been executed" in dup_confirm["error"]


class TestAssessmentScenario8DataIsolation:
    """Scenario 8: Cross-account data isolation."""

    def test_cross_account_isolation(self, store, rohit, maya):
        # Rohit (ACCT-001, ACCT-003, ACCT-004) cannot see ACCT-002
        assert query_operational_data(store, rohit, "lookup_account", account_id="ACCT-002").get("authorized") is False
        assert query_operational_data(store, rohit, "get_orders_for_account", account_id="ACCT-002").get("authorized") is False

        # Maya (ACCT-001, ACCT-002) cannot see ACCT-003
        assert query_operational_data(store, maya, "lookup_account", account_id="ACCT-003").get("authorized") is False


class TestAssessmentScenarioMissingDataAndConflicts:
    """Scenario 11, 12, 13: Non-existent records, source precedence, and deprecated policies."""

    def test_nonexistent_order_returns_error(self, store, manager):
        res = query_operational_data(store, manager, "lookup_order", order_id="ORD-9999")
        assert "error" in res
        assert "not found" in res["error"].lower()

    def test_deprecated_policy_excluded_by_default(self, vector_store):
        results = vector_store.search("response targets", include_deprecated=False)
        for r in results:
            assert r["status"] != "DEPRECATED"
            assert "02_Support_Policy_v2_DEPRECATED" not in r["source_file"]

    def test_customer_agreement_ranks_above_sop(self, vector_store, manager):
        doc_res = search_documents(
            vector_store=vector_store,
            query="cancellation fee waiver",
            session=manager,
            customer_account="ACCT-001",
        )
        results = doc_res["results"]
        assert len(results) >= 2
        # Level 1 agreement comes before Level 2 SOP
        agreement_idx = [i for i, r in enumerate(results) if r["doc_type"] == "customer_agreement"][0]
        sop_idx = [i for i, r in enumerate(results) if r["doc_type"] == "sop"][0]
        assert agreement_idx < sop_idx
