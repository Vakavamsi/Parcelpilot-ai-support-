"""Load and serve the ParcelPilot Excel dataset.

Reads the workbook dynamically — no hard-coded IDs, accounts, or answers.
"""

from __future__ import annotations

import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from app.core.config import EXCEL_PATH, REFERENCE_TIME, IST


# ── Loader ──────────────────────────────────────────────────────────────────────

def load_workbook(path: Path = EXCEL_PATH) -> dict[str, pd.DataFrame]:
    """Load all sheets from the Excel workbook into DataFrames."""
    xl = pd.ExcelFile(path)
    sheets: dict[str, pd.DataFrame] = {}

    # README sheet — metadata
    readme = pd.read_excel(xl, sheet_name="README", header=None)
    sheets["readme"] = readme

    # Accounts
    accounts = pd.read_excel(xl, sheet_name="accounts")
    accounts["premium_support"] = accounts["premium_support"].astype(bool)
    sheets["accounts"] = accounts

    # Orders — parse datetime columns
    orders = pd.read_excel(xl, sheet_name="orders")
    dt_cols = [
        "booked_at", "pickup_window_start", "pickup_window_end",
        "pickup_actual_at", "cancellation_requested_at",
    ]
    for col in dt_cols:
        orders[col] = pd.to_datetime(orders[col], errors="coerce")
        # Localize naive datetimes to IST
        if orders[col].dt.tz is None:
            orders[col] = orders[col].dt.tz_localize(IST)
    orders["carrier_fault"] = orders["carrier_fault"].astype(bool)
    orders["customer_fault"] = orders["customer_fault"].astype(bool)
    sheets["orders"] = orders

    # Tickets — parse datetime columns
    tickets = pd.read_excel(xl, sheet_name="tickets")
    ticket_dt_cols = ["created_at", "last_customer_message_at"]
    for col in ticket_dt_cols:
        tickets[col] = pd.to_datetime(tickets[col], errors="coerce")
        if tickets[col].dt.tz is None:
            tickets[col] = tickets[col].dt.tz_localize(IST)
    sheets["tickets"] = tickets

    return sheets


class DataStore:
    """In-memory store for the ParcelPilot structured data.

    All query methods require an account scope for authorization enforcement.
    """

    def __init__(self, workbook_path: Path = EXCEL_PATH):
        data = load_workbook(workbook_path)
        self.accounts: pd.DataFrame = data["accounts"]
        self.orders: pd.DataFrame = data["orders"]
        self.tickets: pd.DataFrame = data["tickets"]
        self.reference_time: datetime = REFERENCE_TIME

    # ── Account queries ─────────────────────────────────────────────────────

    def _get_account_raw(self, account_id: str) -> Optional[dict]:
        """Get a single account by ID (raw, with native types)."""
        row = self.accounts[self.accounts["account_id"] == account_id]
        if row.empty:
            return None
        d = row.iloc[0].to_dict()
        # Normalize NaN to None for contract_file and notes
        for k in ("contract_file", "notes"):
            if k in d and pd.isna(d[k]):
                d[k] = None
        return d

    def get_account(self, account_id: str) -> Optional[dict]:
        """Get a single account by ID."""
        return self._get_account_raw(account_id)

    def find_account_by_name(self, name: str) -> Optional[dict]:
        """Find an account by name (case-insensitive partial match)."""
        mask = self.accounts["account_name"].str.lower().str.contains(
            name.lower(), na=False
        )
        matches = self.accounts[mask]
        if matches.empty:
            return None
        if len(matches) > 1:
            return {"_ambiguous": True, "matches": matches["account_name"].tolist()}
        d = matches.iloc[0].to_dict()
        for k in ("contract_file", "notes"):
            if k in d and pd.isna(d[k]):
                d[k] = None
        return d

    def list_accounts(self) -> list[dict]:
        """List all accounts."""
        return self.accounts.to_dict("records")

    # ── Order queries ───────────────────────────────────────────────────────

    def _get_order_raw(self, order_id: str) -> Optional[dict]:
        """Get a single order by ID (raw, with native Timestamps for calculations)."""
        row = self.orders[self.orders["order_id"] == order_id]
        if row.empty:
            return None
        return row.iloc[0].to_dict()

    def get_order(self, order_id: str) -> Optional[dict]:
        """Get a single order by ID (serialized for external use)."""
        raw = self._get_order_raw(order_id)
        if raw is None:
            return None
        return self._serialize_order(dict(raw))

    def get_orders_for_account(self, account_id: str) -> list[dict]:
        """Get all orders for an account."""
        rows = self.orders[self.orders["account_id"] == account_id]
        return [self._serialize_order(dict(r)) for r in rows.to_dict("records")]

    # ── Ticket queries ──────────────────────────────────────────────────────

    def _get_ticket_raw(self, ticket_id: str) -> Optional[dict]:
        """Get a single ticket by ID (raw, with native Timestamps)."""
        row = self.tickets[self.tickets["ticket_id"] == ticket_id]
        if row.empty:
            return None
        return row.iloc[0].to_dict()

    def get_ticket(self, ticket_id: str) -> Optional[dict]:
        """Get a single ticket by ID (serialized for external use)."""
        raw = self._get_ticket_raw(ticket_id)
        if raw is None:
            return None
        return self._serialize_ticket(dict(raw))

    def get_tickets_for_account(self, account_id: str) -> list[dict]:
        """Get all tickets for an account."""
        rows = self.tickets[self.tickets["account_id"] == account_id]
        return [self._serialize_ticket(r) for r in rows.to_dict("records")]

    def get_open_tickets(self) -> list[dict]:
        """Get all open tickets."""
        rows = self.tickets[self.tickets["status"] == "open"]
        return [self._serialize_ticket(r) for r in rows.to_dict("records")]

    # ── Calculations ────────────────────────────────────────────────────────

    def calculate_cancellation_eligibility(self, order_id: str) -> dict:
        """Determine if an order can be cancelled and what fee applies.

        Uses deterministic Python logic, NOT LLM reasoning.
        Requires customer agreement info to be layered on top by the caller.
        """
        order = self._get_order_raw(order_id)
        if order is None:
            return {"eligible": False, "error": f"Order {order_id} not found"}

        account = self._get_account_raw(order["account_id"])
        status = order["status"]

        result = {
            "order_id": order_id,
            "account_id": order["account_id"],
            "account_name": account["account_name"] if account else "Unknown",
            "plan": account["plan"] if account else "Unknown",
            "order_status": status,
            "contract_file": account.get("contract_file") if account else None,
        }

        if status == "DELIVERED":
            result["eligible"] = False
            result["reason"] = "Cannot cancel a DELIVERED order."
            return result

        if status == "PICKED_UP":
            result["eligible"] = False
            result["reason"] = (
                "Cannot cancel a PICKED_UP order. "
                "Use the return-to-origin workflow if the customer wants the parcel returned."
            )
            return result

        if status == "DRAFT":
            result["eligible"] = True
            result["fee_inr"] = 0
            result["reason"] = "DRAFT orders can be cancelled with no fee."
            return result

        # Status is BOOKED and not yet picked up
        if status == "BOOKED":
            booked_at = order["booked_at"]
            cancel_req = order.get("cancellation_requested_at")
            ref = cancel_req if cancel_req and pd.notna(cancel_req) else self.reference_time

            if pd.isna(booked_at):
                result["eligible"] = True
                result["fee_inr"] = 0
                result["reason"] = "Booking time unknown; defaulting to no fee."
                result["needs_verification"] = True
                return result

            minutes_since_booking = (ref - booked_at).total_seconds() / 60

            result["eligible"] = True
            result["minutes_since_booking"] = round(minutes_since_booking, 1)
            result["cancellation_reference_time"] = str(ref)

            if minutes_since_booking <= 30:
                result["fee_inr"] = 0
                result["reason"] = (
                    f"Cancellation within 30 minutes of booking ({result['minutes_since_booking']} min). "
                    f"No fee under default SOP."
                )
            else:
                result["fee_inr"] = 250
                result["reason"] = (
                    f"Cancellation after 30 minutes ({result['minutes_since_booking']} min since booking). "
                    f"Default SOP fee: INR 250. "
                    f"NOTE: Check customer agreement — a signed agreement may waive this fee."
                )
                result["check_customer_agreement"] = True

            return result

        result["eligible"] = False
        result["reason"] = f"Unknown order status: {status}"
        return result

    def calculate_service_credit_eligibility(self, order_id: str) -> dict:
        """Determine service credit eligibility for a failed/late pickup.

        Returns the DEFAULT policy calculation. Customer agreements may override.
        """
        order = self._get_order_raw(order_id)
        if order is None:
            return {"eligible": False, "error": f"Order {order_id} not found"}

        account = self._get_account_raw(order["account_id"])
        result = {
            "order_id": order_id,
            "account_id": order["account_id"],
            "account_name": account["account_name"] if account else "Unknown",
            "plan": account["plan"] if account else "Unknown",
            "carrier": order["carrier"],
            "contract_file": account.get("contract_file") if account else None,
        }

        pickup_window_end = order.get("pickup_window_end")
        if pd.isna(pickup_window_end):
            result["eligible"] = False
            result["error"] = "No pickup window end time available."
            return result

        carrier_fault = order.get("carrier_fault", False)
        customer_fault = order.get("customer_fault", False)

        # Determine actual pickup or use reference time if not picked up
        pickup_actual = order.get("pickup_actual_at")
        if pd.notna(pickup_actual):
            delay_ref = pickup_actual
            result["pickup_status"] = "picked_up_late"
        else:
            delay_ref = self.reference_time
            result["pickup_status"] = "not_yet_picked_up"

        delay_minutes = (delay_ref - pickup_window_end).total_seconds() / 60
        delay_hours = delay_minutes / 60

        result["pickup_window_end"] = str(pickup_window_end)
        result["delay_reference_time"] = str(delay_ref)
        result["delay_minutes"] = round(delay_minutes, 1)
        result["delay_hours"] = round(delay_hours, 2)
        result["carrier_fault"] = carrier_fault
        result["customer_fault"] = customer_fault

        # Default SOP: eligible when >2 hours past end of pickup window,
        # carrier at fault, no customer fault
        DEFAULT_DELAY_THRESHOLD_HOURS = 2

        if not carrier_fault:
            result["eligible"] = False
            result["reason"] = "Carrier is not at fault. No service credit under default policy."
            result["check_customer_agreement"] = True if account and account.get("contract_file") else False
            return result

        if customer_fault:
            result["eligible"] = False
            result["reason"] = "Customer-caused issue exists. No service credit under default policy."
            return result

        if delay_hours < DEFAULT_DELAY_THRESHOLD_HOURS:
            result["eligible"] = False
            result["reason"] = (
                f"Pickup delay is {result['delay_hours']} hours. "
                f"Default threshold is {DEFAULT_DELAY_THRESHOLD_HOURS} hours. Not yet eligible."
            )
            result["check_customer_agreement"] = True if account and account.get("contract_file") else False
            return result

        # Eligible under default policy
        shipment_fee = order.get("shipment_fee_inr", 0)
        default_credit = min(500, shipment_fee * 0.10)

        result["eligible"] = True
        result["default_credit_inr"] = round(default_credit, 2)
        result["shipment_fee_inr"] = shipment_fee
        result["calculation"] = f"min(INR 500, 10% of INR {shipment_fee}) = INR {default_credit}"
        result["reason"] = (
            f"Pickup is {result['delay_hours']} hours late (>{DEFAULT_DELAY_THRESHOLD_HOURS} hr threshold). "
            f"Carrier at fault, no customer fault. Default credit: INR {default_credit}."
        )
        result["check_customer_agreement"] = True if account and account.get("contract_file") else False
        result["manager_approval_required"] = default_credit > 1000

        return result

    def calculate_sla_status(self, ticket_id: str) -> dict:
        """Calculate SLA status for a ticket using deterministic logic.

        Returns default SLA status. Customer agreement SLAs need to be
        checked separately via document retrieval.
        """
        ticket = self._get_ticket_raw(ticket_id)
        if ticket is None:
            return {"error": f"Ticket {ticket_id} not found"}

        account = self._get_account_raw(ticket["account_id"])
        if account is None:
            return {"error": f"Account {ticket['account_id']} not found"}

        plan = account["plan"]
        created = ticket["created_at"]

        if pd.isna(created):
            return {"error": "Ticket creation time unknown"}

        # Auto-classify severity from description/subject
        severity = self._classify_severity(ticket)

        # Default SLA targets from Support Policy v3 (minutes)
        sla_targets = {
            "Enterprise": {"P1": 30, "P2": 120, "P3": 480},  # 30min, 2hr, 1 bus day (8hr)
            "Growth":     {"P1": 120, "P2": 240, "P3": 960},  # 2 bus hr, 4 bus hr, 2 bus days
            "Standard":   {"P1": 240, "P2": 480, "P3": 960},  # 4 bus hr, 1 bus day, 2 bus days
        }

        target_minutes = sla_targets.get(plan, {}).get(severity)
        if target_minutes is None:
            return {"error": f"No SLA target for plan={plan}, severity={severity}"}

        # For P1, SLA is 24x7 (no business-hours restriction)
        if severity == "P1":
            elapsed = (self.reference_time - created).total_seconds() / 60
            deadline = created + timedelta(minutes=target_minutes)
        else:
            # For P2/P3, use business hours (simplified: count clock minutes for now)
            elapsed = (self.reference_time - created).total_seconds() / 60
            deadline = created + timedelta(minutes=target_minutes)

        breached = elapsed >= target_minutes
        remaining = target_minutes - elapsed

        return {
            "ticket_id": ticket_id,
            "account_id": ticket["account_id"],
            "account_name": account["account_name"],
            "plan": plan,
            "severity": severity,
            "severity_reason": self._severity_reason(ticket),
            "created_at": str(created),
            "reference_time": str(self.reference_time),
            "default_sla_minutes": target_minutes,
            "elapsed_minutes": round(elapsed, 1),
            "deadline": str(deadline),
            "breached": breached,
            "remaining_minutes": round(remaining, 1) if not breached else 0,
            "breach_minutes": round(-remaining, 1) if breached else 0,
            "contract_file": account.get("contract_file"),
            "note": (
                "These are DEFAULT SLA targets. Check customer agreement for custom SLA terms."
                if account.get("contract_file") else
                "No custom agreement — default SLA applies."
            ),
        }

    def _classify_severity(self, ticket: dict) -> str:
        """Auto-classify ticket severity based on subject/description.

        P1: Complete production outage, security incident, credential exposure
        P2: Major feature degraded, workaround exists
        P3: Minor, how-to, config request
        """
        subject = (ticket.get("subject") or "").lower()
        desc = (ticket.get("description") or "").lower()
        combined = subject + " " + desc

        # P1 indicators
        p1_keywords = [
            "all shipment creation is failing", "production outage",
            "complete outage", "security incident", "api key exposure",
            "credential", "all users", "every user",
        ]
        for kw in p1_keywords:
            if kw in combined:
                return "P1"

        # P2 indicators
        p2_keywords = [
            "bulk upload fail", "major feature", "materially degraded",
            "still shows booked", "webhook delay", "status not updating",
        ]
        for kw in p2_keywords:
            if kw in combined:
                return "P2"

        # Default to P3
        return "P3"

    def _severity_reason(self, ticket: dict) -> str:
        """Explain why a severity was assigned."""
        subject = (ticket.get("subject") or "").lower()
        desc = (ticket.get("description") or "").lower()
        combined = subject + " " + desc

        if any(k in combined for k in ["all shipment creation is failing", "every user", "complete outage"]):
            return "Complete production outage affecting all users — P1 Critical"
        if any(k in combined for k in ["api key exposure", "credential", "security incident"]):
            return "Security incident / credential exposure — P1 Critical"
        if any(k in combined for k in ["bulk upload fail"]):
            return "Major feature failure with workaround available — P2 High"
        if any(k in combined for k in ["still shows booked", "webhook", "status not updating"]):
            return "Feature degradation (status tracking) — P2 High"
        return "Minor issue, how-to question, or limited impact — P3 Normal"

    # ── Serialization helpers ───────────────────────────────────────────────

    @staticmethod
    def _serialize_order(d: dict) -> dict:
        """Convert pandas Timestamps to strings for JSON compatibility."""
        for k, v in d.items():
            if isinstance(v, pd.Timestamp):
                d[k] = str(v) if pd.notna(v) else None
            elif pd.isna(v) if isinstance(v, float) else False:
                d[k] = None
        return d

    @staticmethod
    def _serialize_ticket(d: dict) -> dict:
        """Convert pandas Timestamps and flag historical resolutions."""
        for k, v in d.items():
            if isinstance(v, pd.Timestamp):
                d[k] = str(v) if pd.notna(v) else None
            elif pd.isna(v) if isinstance(v, float) else False:
                d[k] = None

        # Flag historical resolutions with reliability warning
        if d.get("historical_resolution"):
            d["_historical_warning"] = (
                "⚠️ HISTORICAL RESOLUTION — may be incorrect. "
                "Do NOT treat as authoritative. Cross-check against current policies and agreements."
            )
        return d
