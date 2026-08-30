"""Tests for document retrieval and source authority."""

import pytest
from app.retrieval.pdf_processor import process_all_documents, DocumentChunk
from app.retrieval.vector_store import DocumentVectorStore
from app.tools.document_search import search_documents
from app.auth.models import MOCK_USERS


@pytest.fixture(scope="module")
def chunks():
    """Process documents once for all tests in this module."""
    return process_all_documents()


@pytest.fixture(scope="module")
def vector_store(chunks):
    """Build vector store once for all tests."""
    return DocumentVectorStore(chunks)


@pytest.fixture
def manager():
    return MOCK_USERS["priya"]


@pytest.fixture
def agent_rohit():
    return MOCK_USERS["rohit"]


class TestPDFProcessing:
    def test_all_documents_processed(self, chunks):
        assert len(chunks) >= 20  # Should have 30 chunks from 6 docs

    def test_metadata_attached(self, chunks):
        for chunk in chunks:
            assert chunk.metadata.source_file
            assert chunk.metadata.doc_type
            assert chunk.metadata.status

    def test_authority_levels_correct(self, chunks):
        customer_agreements = [c for c in chunks if c.metadata.doc_type == "customer_agreement"]
        policies = [c for c in chunks if c.metadata.doc_type == "policy"]
        deprecated = [c for c in chunks if c.metadata.doc_type == "deprecated_policy"]

        assert all(c.metadata.authority_level == 1 for c in customer_agreements)
        assert all(c.metadata.authority_level == 2 for c in policies)
        assert all(c.metadata.authority_level == 5 for c in deprecated)


class TestVectorStore:
    def test_index_count(self, vector_store):
        assert vector_store.count() >= 20

    def test_search_returns_results(self, vector_store):
        results = vector_store.search("cancellation fee", n_results=3)
        assert len(results) > 0

    def test_deprecated_excluded_by_default(self, vector_store):
        results = vector_store.search("response targets", include_deprecated=False)
        for r in results:
            assert r["status"] != "DEPRECATED"

    def test_deprecated_included_when_requested(self, vector_store):
        results = vector_store.search("response targets", include_deprecated=True, n_results=10)
        statuses = [r["status"] for r in results]
        assert "DEPRECATED" in statuses

    def test_customer_filter(self, vector_store):
        results = vector_store.search("support terms", customer_account="ACCT-001", n_results=5)
        for r in results:
            # Should be either ACCT-001 specific or general (non-customer) docs
            assert r["customer_account"] in ("ACCT-001", "")

    def test_authority_sorted(self, vector_store):
        results = vector_store.search("cancellation fee waiver", n_results=5)
        if len(results) >= 2:
            # Customer agreements (auth=1) should come before policies (auth=2)
            authority_levels = [r["authority_level"] for r in results]
            assert authority_levels == sorted(authority_levels)


class TestDocumentSearch:
    def test_search_with_auth(self, vector_store, manager):
        result = search_documents(
            vector_store=vector_store,
            query="cancellation policy",
            session=manager,
        )
        assert result["authorized"] is True
        assert len(result["results"]) > 0

    def test_authority_descriptions_present(self, vector_store, manager):
        result = search_documents(
            vector_store=vector_store,
            query="cancellation policy",
            session=manager,
        )
        for r in result["results"]:
            assert "authority_description" in r

    def test_agent_cannot_access_other_customer_agreement(self, vector_store, agent_rohit):
        """Rohit can't access ACCT-002 agreement."""
        result = search_documents(
            vector_store=vector_store,
            query="service credit terms",
            session=agent_rohit,
            customer_account="ACCT-002",
        )
        assert result.get("authorized") is False or len(result.get("results", [])) == 0


class TestSourceReliability:
    def test_northstar_cancellation_retrieval(self, vector_store, manager):
        """Key test: searching for Northstar cancellation should return
        the agreement (waives fees) ranked above the SOP (charges fees)."""
        result = search_documents(
            vector_store=vector_store,
            query="Northstar cancellation fee",
            session=manager,
            customer_account="ACCT-001",
        )
        results = result["results"]
        assert len(results) >= 2

        # Customer agreement should be first (authority_level=1)
        agreement_results = [r for r in results if r["doc_type"] == "customer_agreement"]
        sop_results = [r for r in results if r["doc_type"] == "sop"]

        assert len(agreement_results) > 0, "Northstar agreement not found"
        # Agreement should rank before SOP
        if agreement_results and sop_results:
            assert results.index(agreement_results[0]) < results.index(sop_results[0])

    def test_lumenworks_service_credit_retrieval(self, vector_store, manager):
        """LumenWorks agreement has custom service credit terms."""
        result = search_documents(
            vector_store=vector_store,
            query="failed pickup service credit",
            session=manager,
            customer_account="ACCT-002",
        )
        results = result["results"]
        agreement_results = [r for r in results if r["doc_type"] == "customer_agreement"]
        assert len(agreement_results) > 0
