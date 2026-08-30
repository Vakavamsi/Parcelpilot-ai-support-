"""Tool 1: Document search/retrieval.

Searches policies, agreements, SOPs, and product documentation.
Returns results with full metadata for citation and authority ranking.
"""

from __future__ import annotations

from typing import Optional

from app.auth.models import UserSession, check_account_access, AuthorizationError


def search_documents(
    vector_store,
    query: str,
    session: UserSession,
    doc_type: Optional[str] = None,
    customer_account: Optional[str] = None,
    include_deprecated: bool = False,
    n_results: int = 5,
) -> dict:
    """Search documents with authorization and metadata.

    Args:
        vector_store: DocumentVectorStore instance
        query: Natural language query
        session: Current user session for auth
        doc_type: Filter by type (policy, sop, customer_agreement, product_guide)
        customer_account: Filter by customer account
        include_deprecated: Whether to include deprecated docs
        n_results: Max results to return

    Returns:
        dict with "results" list and metadata
    """
    # If searching for a specific customer's agreement,
    # verify the user has access to that account
    if customer_account:
        try:
            check_account_access(session, customer_account)
        except AuthorizationError as e:
            return {
                "results": [],
                "error": str(e),
                "authorized": False,
            }

    results = vector_store.search(
        query=query,
        n_results=n_results,
        doc_type=doc_type,
        customer_account=customer_account,
        include_deprecated=include_deprecated,
    )

    # Filter out customer agreements for accounts the user can't access
    if not session.can_view_all_customer_agreements:
        filtered = []
        for r in results:
            if r["doc_type"] == "customer_agreement" and r["customer_account"]:
                try:
                    check_account_access(session, r["customer_account"])
                    filtered.append(r)
                except AuthorizationError:
                    continue  # Skip unauthorized customer agreements
            else:
                filtered.append(r)
        results = filtered

    # Add authority context to each result
    for r in results:
        r["authority_description"] = _describe_authority(r)
        if r["status"] == "DEPRECATED":
            r["warning"] = (
                "⚠️ DEPRECATED document — DO NOT use for current decisions. "
                "This is retained for historical reference only."
            )

    return {
        "results": results,
        "query": query,
        "result_count": len(results),
        "include_deprecated": include_deprecated,
        "authorized": True,
    }


def _describe_authority(result: dict) -> str:
    """Generate a human-readable authority description."""
    doc_type = result.get("doc_type", "")
    status = result.get("status", "")

    if doc_type == "customer_agreement":
        name = result.get("customer_name", "Unknown")
        return (
            f"Customer-specific agreement ({name}) — HIGHEST authority. "
            f"Overrides default policies for this customer."
        )
    if doc_type == "policy" and status == "CURRENT":
        return "Current support policy — applies unless overridden by customer agreement."
    if doc_type == "sop" and status == "CURRENT":
        return "Current SOP — standard procedure unless overridden by customer agreement."
    if doc_type == "product_guide":
        return "Product documentation — factual product capabilities and known issues."
    if doc_type == "deprecated_policy":
        return "DEPRECATED policy — DO NOT use for current decisions."
    return f"Document type: {doc_type}, status: {status}"
