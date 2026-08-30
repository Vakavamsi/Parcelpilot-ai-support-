"""Tool 2: Structured data lookup and calculation.

Safely queries the Excel-backed operational data with authorization.
All calculations are deterministic Python, not LLM reasoning.
"""

from __future__ import annotations

from typing import Optional

from app.data.loader import DataStore
from app.auth.models import (
    UserSession, AuthorizationError,
    check_account_access, check_ticket_access, is_security_sensitive,
)


def query_operational_data(
    store: DataStore,
    session: UserSession,
    operation: str,
    **params,
) -> dict:
    """Unified entry point for structured data operations.

    Args:
        store: DataStore instance
        session: Current user session
        operation: One of: lookup_account, lookup_order, lookup_ticket,
                   get_orders_for_account, get_tickets_for_account,
                   get_open_tickets, calculate_cancellation, calculate_service_credit,
                   calculate_sla
        **params: Operation-specific parameters

    Returns:
        dict with result data or error
    """
    try:
        if operation == "lookup_account":
            return _lookup_account(store, session, **params)
        elif operation == "lookup_order":
            return _lookup_order(store, session, **params)
        elif operation == "lookup_ticket":
            return _lookup_ticket(store, session, **params)
        elif operation == "get_orders_for_account":
            return _get_orders_for_account(store, session, **params)
        elif operation == "get_tickets_for_account":
            return _get_tickets_for_account(store, session, **params)
        elif operation == "get_open_tickets":
            return _get_open_tickets(store, session)
        elif operation == "calculate_cancellation":
            return _calculate_cancellation(store, session, **params)
        elif operation == "calculate_service_credit":
            return _calculate_service_credit(store, session, **params)
        elif operation == "calculate_sla":
            return _calculate_sla(store, session, **params)
        else:
            return {"error": f"Unknown operation: {operation}. Supported: lookup_account, lookup_order, lookup_ticket, get_orders_for_account, get_tickets_for_account, get_open_tickets, calculate_cancellation, calculate_service_credit, calculate_sla"}
    except AuthorizationError as e:
        return {"error": str(e), "authorized": False}
    except Exception as e:
        return {"error": f"Data lookup failed: {str(e)}"}


def _lookup_account(store: DataStore, session: UserSession, account_id: str = None, account_name: str = None, **_) -> dict:
    if not account_id and not account_name:
        return {"error": "Provide account_id or account_name"}

    if account_id:
        check_account_access(session, account_id)
        account = store.get_account(account_id)
        if not account:
            return {"error": f"Account {account_id} not found"}
        return {"account": account}

    # Name search
    result = store.find_account_by_name(account_name)
    if not result:
        return {"error": f"No account found matching '{account_name}'"}
    if result.get("_ambiguous"):
        return {"error": f"Ambiguous name '{account_name}'. Matches: {result['matches']}. Please specify the account ID."}
    check_account_access(session, result["account_id"])
    return {"account": result}


def _lookup_order(store: DataStore, session: UserSession, order_id: str = None, **_) -> dict:
    if not order_id:
        return {"error": "Provide order_id"}
    order = store.get_order(order_id)
    if not order:
        return {"error": f"Order {order_id} not found"}
    check_account_access(session, order["account_id"])
    account = store.get_account(order["account_id"])
    return {
        "order": order,
        "account": account,
    }


def _lookup_ticket(store: DataStore, session: UserSession, ticket_id: str = None, **_) -> dict:
    if not ticket_id:
        return {"error": "Provide ticket_id"}
    ticket = store.get_ticket(ticket_id)
    if not ticket:
        return {"error": f"Ticket {ticket_id} not found"}
    check_account_access(session, ticket["account_id"])

    # Security-sensitive check
    raw = store._get_ticket_raw(ticket_id)
    if raw and is_security_sensitive(raw) and not session.can_access_security_tickets:
        return {
            "error": f"Ticket {ticket_id} contains security-sensitive information. "
                     f"Access restricted to operations_admin role.",
            "authorized": False,
        }

    account = store.get_account(ticket["account_id"])
    return {
        "ticket": ticket,
        "account": account,
    }


def _get_orders_for_account(store: DataStore, session: UserSession, account_id: str = None, **_) -> dict:
    if not account_id:
        return {"error": "Provide account_id"}
    check_account_access(session, account_id)
    orders = store.get_orders_for_account(account_id)
    return {"orders": orders, "count": len(orders), "account_id": account_id}


def _get_tickets_for_account(store: DataStore, session: UserSession, account_id: str = None, **_) -> dict:
    if not account_id:
        return {"error": "Provide account_id"}
    check_account_access(session, account_id)
    tickets = store.get_tickets_for_account(account_id)

    # Filter out security-sensitive tickets for non-admins
    if not session.can_access_security_tickets:
        raw_tickets = [store._get_ticket_raw(t["ticket_id"]) for t in tickets]
        filtered = []
        for t, raw in zip(tickets, raw_tickets):
            if raw and is_security_sensitive(raw):
                filtered.append({
                    "ticket_id": t["ticket_id"],
                    "status": t["status"],
                    "note": "Security-sensitive ticket — details restricted. Contact operations_admin.",
                })
            else:
                filtered.append(t)
        tickets = filtered

    return {"tickets": tickets, "count": len(tickets), "account_id": account_id}


def _get_open_tickets(store: DataStore, session: UserSession) -> dict:
    all_open = store.get_open_tickets()

    # Filter by authorized accounts
    authorized = []
    for t in all_open:
        try:
            check_account_access(session, t["account_id"])
            # Also filter security-sensitive
            raw = store._get_ticket_raw(t["ticket_id"])
            if raw and is_security_sensitive(raw) and not session.can_access_security_tickets:
                authorized.append({
                    "ticket_id": t["ticket_id"],
                    "account_id": t["account_id"],
                    "status": t["status"],
                    "note": "Security-sensitive — details restricted.",
                })
            else:
                authorized.append(t)
        except AuthorizationError:
            continue

    return {"tickets": authorized, "count": len(authorized)}


def _calculate_cancellation(store: DataStore, session: UserSession, order_id: str = None, **_) -> dict:
    if not order_id:
        return {"error": "Provide order_id"}
    # First check authorization
    order = store.get_order(order_id)
    if not order:
        return {"error": f"Order {order_id} not found"}
    check_account_access(session, order["account_id"])

    result = store.calculate_cancellation_eligibility(order_id)
    result["note"] = (
        "This is the DEFAULT policy calculation. "
        "If the customer has a signed agreement, check it for overrides "
        "(e.g., cancellation fee waivers)."
    )
    return result


def _calculate_service_credit(store: DataStore, session: UserSession, order_id: str = None, **_) -> dict:
    if not order_id:
        return {"error": "Provide order_id"}
    order = store.get_order(order_id)
    if not order:
        return {"error": f"Order {order_id} not found"}
    check_account_access(session, order["account_id"])

    result = store.calculate_service_credit_eligibility(order_id)
    result["note"] = (
        "This is the DEFAULT policy calculation. "
        "If the customer has a signed agreement, check it for custom credit terms "
        "(e.g., different delay thresholds or fixed credit amounts)."
    )
    return result


def _calculate_sla(store: DataStore, session: UserSession, ticket_id: str = None, **_) -> dict:
    if not ticket_id:
        return {"error": "Provide ticket_id"}
    ticket = store.get_ticket(ticket_id)
    if not ticket:
        return {"error": f"Ticket {ticket_id} not found"}
    check_account_access(session, ticket["account_id"])

    result = store.calculate_sla_status(ticket_id)
    return result
