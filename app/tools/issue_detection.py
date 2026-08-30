"""Proactive Issue Detection — identifies patterns across support activity.

Uses actual dataset to find:
- SLA breaches and at-risk tickets
- Recurring complaints (similar tickets)
- Known issue correlations
- Carrier patterns
- Cross-account impact
"""

from __future__ import annotations

from collections import Counter
from typing import Optional

from app.data.loader import DataStore
from app.auth.models import UserSession, check_account_access, AuthorizationError


def detect_issues(store: DataStore, session: UserSession) -> dict:
    """Run proactive issue detection across all authorized data.

    Returns a structured report of detected issues sorted by priority.
    """
    issues = []

    # 1. SLA breach detection
    sla_issues = _detect_sla_breaches(store, session)
    issues.extend(sla_issues)

    # 2. Recurring complaints
    recurring = _detect_recurring_issues(store, session)
    issues.extend(recurring)

    # 3. Known issue correlation
    known = _detect_known_issue_correlations(store, session)
    issues.extend(known)

    # 4. Carrier pattern analysis
    carrier = _detect_carrier_patterns(store, session)
    issues.extend(carrier)

    # 5. Cross-account impact
    cross = _detect_cross_account_impact(store, session)
    issues.extend(cross)

    # Sort by priority (Critical > High > Medium > Low)
    priority_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    issues.sort(key=lambda x: priority_order.get(x.get("priority", "Low"), 4))

    return {
        "detected_issues": issues,
        "total_count": len(issues),
        "critical_count": sum(1 for i in issues if i["priority"] == "Critical"),
        "high_count": sum(1 for i in issues if i["priority"] == "High"),
        "reference_time": str(store.reference_time),
    }


def _detect_sla_breaches(store: DataStore, session: UserSession) -> list[dict]:
    """Find tickets that have breached or are at risk of breaching SLA."""
    issues = []
    open_tickets = store.get_open_tickets()

    for ticket in open_tickets:
        try:
            check_account_access(session, ticket["account_id"])
        except AuthorizationError:
            continue

        sla = store.calculate_sla_status(ticket["ticket_id"])
        if "error" in sla:
            continue

        if sla.get("breached"):
            issues.append({
                "type": "SLA_BREACH",
                "priority": "Critical" if sla["severity"] == "P1" else "High",
                "title": f"SLA BREACHED: {ticket['ticket_id']} ({sla['severity']})",
                "description": (
                    f"Ticket {ticket['ticket_id']} for {sla['account_name']} has breached "
                    f"its {sla['severity']} SLA by {sla['breach_minutes']:.0f} minutes. "
                    f"Default target: {sla['default_sla_minutes']} minutes."
                ),
                "ticket_id": ticket["ticket_id"],
                "account_id": ticket["account_id"],
                "severity": sla["severity"],
                "breach_minutes": sla["breach_minutes"],
                "action": "Immediate escalation recommended.",
                "check_agreement": bool(sla.get("contract_file")),
            })
        elif sla.get("remaining_minutes", 999) < 30:
            issues.append({
                "type": "SLA_AT_RISK",
                "priority": "High",
                "title": f"SLA AT RISK: {ticket['ticket_id']} ({sla['severity']})",
                "description": (
                    f"Ticket {ticket['ticket_id']} for {sla['account_name']} has "
                    f"{sla['remaining_minutes']:.0f} minutes remaining on {sla['severity']} SLA."
                ),
                "ticket_id": ticket["ticket_id"],
                "account_id": ticket["account_id"],
                "remaining_minutes": sla["remaining_minutes"],
                "action": "Prioritize response before SLA breach.",
            })

    return issues


def _detect_recurring_issues(store: DataStore, session: UserSession) -> list[dict]:
    """Find recurring complaints based on similar ticket subjects."""
    issues = []
    all_tickets = []

    for account in store.list_accounts():
        try:
            check_account_access(session, account["account_id"])
            tickets = store.get_tickets_for_account(account["account_id"])
            all_tickets.extend(tickets)
        except AuthorizationError:
            continue

    # Look for similar subjects (keyword matching)
    subject_keywords = Counter()
    ticket_by_keyword = {}

    keyword_groups = {
        "bulk upload": [],
        "shipment creation": [],
        "webhook": [],
        "status": [],
        "cancellation": [],
        "api key": [],
    }

    for ticket in all_tickets:
        subject = (ticket.get("subject") or "").lower()
        for keyword, group in keyword_groups.items():
            if keyword in subject:
                group.append(ticket.get("ticket_id", "unknown"))

    for keyword, ticket_ids in keyword_groups.items():
        if len(ticket_ids) >= 2:
            issues.append({
                "type": "RECURRING_ISSUE",
                "priority": "Medium",
                "title": f"Recurring issue: '{keyword}' ({len(ticket_ids)} tickets)",
                "description": (
                    f"Found {len(ticket_ids)} tickets mentioning '{keyword}': "
                    f"{', '.join(ticket_ids)}. "
                    f"This may indicate a systemic problem requiring investigation."
                ),
                "ticket_ids": ticket_ids,
                "action": "Review tickets for common root cause.",
            })

    return issues


def _detect_known_issue_correlations(store: DataStore, session: UserSession) -> list[dict]:
    """Match open tickets to known product issues."""
    issues = []
    open_tickets = store.get_open_tickets()

    # Known issues from Product Operations Guide (extracted during analysis)
    known_issues = {
        "KI-208": {
            "title": "Bulk Upload failures on large CSVs",
            "keywords": ["bulk upload", "csv", "upload fail"],
            "status": "Investigating",
        },
        "KI-211": {
            "title": "SwiftShip pickup webhook delay",
            "keywords": ["swiftship", "webhook", "still shows booked", "pickup"],
            "status": "Monitoring",
        },
    }

    for ticket in open_tickets:
        try:
            check_account_access(session, ticket["account_id"])
        except AuthorizationError:
            continue

        combined = (
            (ticket.get("subject") or "") + " " + (ticket.get("description") or "")
        ).lower()

        for ki_id, ki_info in known_issues.items():
            matches = sum(1 for kw in ki_info["keywords"] if kw in combined)
            if matches >= 2:
                issues.append({
                    "type": "KNOWN_ISSUE_CORRELATION",
                    "priority": "Medium",
                    "title": f"Ticket {ticket['ticket_id']} likely related to {ki_id}",
                    "description": (
                        f"Ticket {ticket['ticket_id']} matches known issue {ki_id}: "
                        f"{ki_info['title']} (Status: {ki_info['status']}). "
                        f"Use known workaround if available."
                    ),
                    "ticket_id": ticket["ticket_id"],
                    "known_issue": ki_id,
                    "ki_status": ki_info["status"],
                    "action": f"Apply {ki_id} workaround. Link ticket to known issue.",
                })

    return issues


def _detect_carrier_patterns(store: DataStore, session: UserSession) -> list[dict]:
    """Analyze carrier fault patterns across orders."""
    issues = []

    carrier_faults = Counter()
    carrier_totals = Counter()

    for account in store.list_accounts():
        try:
            check_account_access(session, account["account_id"])
            orders = store.get_orders_for_account(account["account_id"])
            for order in orders:
                carrier = order.get("carrier", "Unknown")
                carrier_totals[carrier] += 1
                if order.get("carrier_fault"):
                    carrier_faults[carrier] += 1
        except AuthorizationError:
            continue

    for carrier, fault_count in carrier_faults.items():
        total = carrier_totals[carrier]
        if fault_count > 0:
            rate = fault_count / total if total > 0 else 0
            issues.append({
                "type": "CARRIER_PATTERN",
                "priority": "Medium" if rate < 0.5 else "High",
                "title": f"Carrier fault pattern: {carrier} ({fault_count}/{total} orders)",
                "description": (
                    f"Carrier {carrier} has {fault_count} fault(s) out of {total} orders "
                    f"({rate:.0%} fault rate). "
                    f"Review carrier performance and consider escalation."
                ),
                "carrier": carrier,
                "fault_count": fault_count,
                "total_orders": total,
                "fault_rate": round(rate, 2),
                "action": "Review carrier SLA and consider escalation to carrier management.",
            })

    return issues


def _detect_cross_account_impact(store: DataStore, session: UserSession) -> list[dict]:
    """Detect issues affecting multiple accounts simultaneously."""
    issues = []
    open_tickets = store.get_open_tickets()

    # Group by approximate issue type
    p1_accounts = set()
    for ticket in open_tickets:
        try:
            check_account_access(session, ticket["account_id"])
        except AuthorizationError:
            continue

        sla = store.calculate_sla_status(ticket["ticket_id"])
        if sla.get("severity") == "P1":
            p1_accounts.add(ticket["account_id"])

    if len(p1_accounts) >= 2:
        issues.append({
            "type": "CROSS_ACCOUNT_IMPACT",
            "priority": "Critical",
            "title": f"Multiple P1 incidents across {len(p1_accounts)} accounts",
            "description": (
                f"P1 incidents detected across {len(p1_accounts)} accounts: "
                f"{', '.join(p1_accounts)}. "
                f"This may indicate a platform-wide issue requiring incident management."
            ),
            "affected_accounts": list(p1_accounts),
            "action": "Activate incident management process. Check for platform-wide root cause.",
        })

    return issues
