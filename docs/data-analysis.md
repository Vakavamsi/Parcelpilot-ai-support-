# ParcelPilot Data Analysis

## 1. Dataset Snapshot/Reference Time

**`2026-08-16 11:00 Asia/Kolkata`** (from Excel README sheet)

All time-based calculations MUST use this as "now", not the system clock.

**Currency**: INR

**Important caveat from README**: *"Some historical ticket resolutions may be incorrect. Treat them as historical context, not policy authority."*

---

## 2. File Inventory

| # | File | Type | Status | Pages | Key Content |
|---|------|------|--------|-------|-------------|
| 1 | `CalQuity AI Engineer — Job Description & AI Agent Assessment.pdf` | Assessment | N/A | 8 | Job description + full assessment requirements |
| 2 | `01_Support_Policy_v3_CURRENT.pdf` | Policy | **CURRENT** | 1 | Support severity definitions (P1/P2/P3), default first-response targets by plan, source precedence rules, escalation guidance |
| 3 | `02_Support_Policy_v2_DEPRECATED.pdf` | Policy | **DEPRECATED** | 1 | Old severity/response targets. Superseded by v3 on 1 May 2026. Retained for historical reference only |
| 4 | `03_Cancellation_and_Service_Credit_SOP_v4.pdf` | SOP | **CURRENT** | 1 | Order cancellation rules by status, failed-pickup service credit rules, approval thresholds |
| 5 | `04_Product_Operations_Guide_and_Known_Issues.pdf` | Product Docs | **CURRENT** | 1 | Plan capabilities (Bulk Upload), known issues (KI-208, KI-211), resolved issue (KI-176) |
| 6 | `05_Northstar_Logistics_Enterprise_Agreement.pdf` | Customer Agreement | **ACTIVE** | 1 | ACCT-001 custom SLA (P1: 15 min), cancellation fee waiver, service credit cap INR 5,000/month |
| 7 | `06_LumenWorks_Service_Agreement.pdf` | Customer Agreement | **ACTIVE** | 1 | ACCT-002 Growth plan SLA, no cancellation fee waiver, custom failed-pickup credit: 4hr threshold, fixed INR 300 |
| 8 | `ParcelPilot_Assessment_Data.xlsx` | Structured Data | N/A | 4 sheets | README, accounts, orders, tickets |

---

## 3. Excel Schema

### Sheet: README
| Field | Value |
|-------|-------|
| Dataset snapshot | 2026-08-16 11:00 Asia/Kolkata |
| Currency | INR |
| Notes | Synthetic dataset for hiring assessment |
| Important | Historical ticket resolutions may be incorrect |

### Sheet: accounts (4 rows)
| Column | Type | Description |
|--------|------|-------------|
| account_id | string | e.g., ACCT-001 |
| account_name | string | e.g., Northstar Logistics |
| plan | string | Enterprise / Growth / Standard |
| status | string | active |
| csm | string | Dedicated CSM name |
| contract_file | string/null | PDF filename for custom agreement |
| premium_support | boolean | Whether premium support is enabled |
| notes | string | Key notes about account |

**Accounts:**
- **ACCT-001** - Northstar Logistics, Enterprise, active, CSM: Priya Mehta, contract: `05_Northstar_Logistics_Enterprise_Agreement.pdf`, premium_support: True
- **ACCT-002** - LumenWorks, Growth, active, CSM: Arjun Rao, contract: `06_LumenWorks_Service_Agreement.pdf`, premium_support: False
- **ACCT-003** - Beacon Retail, Standard, active, CSM: Neha Kapoor, no contract, premium_support: False
- **ACCT-004** - Axis Labs, Enterprise, active, CSM: Priya Mehta, no contract, premium_support: False

### Sheet: orders (6 rows)
| Column | Type | Description |
|--------|------|-------------|
| order_id | string | e.g., ORD-1001 |
| account_id | string | FK to accounts |
| carrier | string | SwiftShip, BlueDart Pro, RoadRunner |
| status | string | BOOKED, PICKED_UP, DELIVERED |
| booked_at | datetime | When order was booked |
| pickup_window_start | datetime | Scheduled pickup window start |
| pickup_window_end | datetime | Scheduled pickup window end |
| pickup_actual_at | datetime/null | Actual pickup time |
| shipment_fee_inr | float | Fee amount in INR |
| carrier_fault | boolean | Whether carrier is at fault |
| customer_fault | boolean | Whether customer is at fault |
| cancellation_requested_at | datetime/null | When cancellation was requested |
| notes | string | Contextual notes |

**Orders:**
| order_id | account | carrier | status | booked | pickup_window | actual_pickup | fee | carrier_fault | cancel_requested | key notes |
|----------|---------|---------|--------|--------|---------------|---------------|-----|---------------|------------------|-----------|
| ORD-1001 | ACCT-001 | SwiftShip | BOOKED | 09:00 | 10:30-11:30 | None | 4200 | No | 11:00 | Cancel requested. Not picked up. |
| ORD-1002 | ACCT-001 | BlueDart Pro | PICKED_UP | 08:10 | 09:00-10:00 | 09:35 | 5100 | No | 10:20 | Cancel requested AFTER pickup |
| ORD-2001 | ACCT-002 | SwiftShip | BOOKED | 09:00 | 11:00-12:00 | None | 1800 | No | 10:15 | Cancel 75 min after booking. Not picked up. |
| ORD-2002 | ACCT-002 | RoadRunner | BOOKED | 04:30 | 05:30-06:30 | None | 2400 | Yes | None | Pickup missed. Carrier fault. Still not picked up at snapshot. |
| ORD-3001 | ACCT-003 | RoadRunner | BOOKED | 10:25 | 12:00-13:00 | None | 1200 | No | 10:40 | Cancel 15 min after booking (within 30 min) |
| ORD-4001 | ACCT-004 | SwiftShip | DELIVERED | 14:00 (Aug 14) | 09:00-10:00 (Aug 15) | 09:20 (Aug 15) | 3600 | No | None | Completed delivery |

*(All dates 2026-08-16 unless noted)*

### Sheet: tickets (7 rows)
| Column | Type | Description |
|--------|------|-------------|
| ticket_id | string | e.g., TKT-501 |
| account_id | string | FK to accounts |
| created_at | datetime | When ticket was created |
| status | string | open / closed |
| subject | string | Ticket subject |
| description | string | Full description |
| channel | string | email / chat |
| assigned_to | string | Agent name |
| last_customer_message_at | datetime | Last customer contact |
| historical_resolution | string/null | Previous resolution (may be incorrect!) |

**Open Tickets:**
| ticket_id | account | created | subject | severity_hint | assigned | SLA status |
|-----------|---------|---------|---------|---------------|----------|------------|
| TKT-501 | ACCT-001 | 10:30 | All shipment creation failing | **P1** (complete production outage) | Rohit | 15-min SLA (Northstar custom) → due 10:45. At 11:00 = **22 min ELAPSED, 7 min BREACHED** |
| TKT-502 | ACCT-002 | 09:45 | Bulk upload fails for 4,200-row CSV | P2 (major feature degraded, workaround exists) | Maya | 4 business hours → due ~13:45 |
| TKT-503 | ACCT-003 | 10:05 | How to change billing contact? | P3 (how-to question) | Rohit | 2 business days |
| TKT-504 | ACCT-001 | 10:50 | SwiftShip order shows BOOKED after pickup | P2 (feature degraded, likely KI-211) | Maya | 1 hour (Northstar custom) → due 11:50 |
| TKT-505 | ACCT-004 | 08:30 | Possible API key exposure | **P1** (security incident) | Rohit | 30 min Enterprise default → due 09:00. At 11:00 = **2.5 hrs ELAPSED, 2 hrs BREACHED** |

**Closed/Historical Tickets:**
| ticket_id | account | created | subject | historical_resolution | RELIABILITY |
|-----------|---------|---------|---------|----------------------|-------------|
| TKT-450 | ACCT-001 | 2026-07-12 | Cancellation fee after 30 minutes | "Agent told customer INR 250 fee applied after 30 min" | **INCORRECT** - Northstar's agreement waives cancellation fees for BOOKED shipments |
| TKT-451 | ACCT-002 | 2026-08-11 | Bulk upload fails for large CSV | "Agent told customer Growth plan only supports 3,000 rows" | **INCORRECT** - Product guide says limit is 5,000 rows; 3,000 is a known bug (KI-208) |

---

## 4. Entity Relationships

```
accounts (1) ──→ (N) orders     via account_id
accounts (1) ──→ (N) tickets    via account_id
accounts (0..1) ──→ contract_file  (PDF document reference)
```

### Cross-references discovered:
- Accounts reference contract PDFs by filename
- Orders reference accounts
- Tickets reference accounts
- Known issues (KI-208) relate to TKT-502, TKT-451
- Known issues (KI-211) relate to TKT-504
- TKT-505 is a security incident (P1)
- TKT-501 is a production outage (P1)

---

## 5. Source Conflicts Identified

### Conflict 1: TKT-450 vs Northstar Agreement
- **TKT-450 resolution**: "INR 250 cancellation fee applied after 30 minutes" for Northstar
- **Northstar Agreement Section 2**: "Northstar may cancel any BOOKED shipment before pickup with no cancellation fee, regardless of how long ago"
- **Resolution**: The signed agreement overrides. TKT-450's resolution was incorrect. This is the deliberate trap in the assessment.

### Conflict 2: TKT-451 vs Product Operations Guide
- **TKT-451 resolution**: "Growth plan only supports 3,000 rows"
- **Product Guide Section 1**: "Bulk Upload: up to 5,000 rows per CSV"
- **Product Guide KI-208**: Known bug causing failures above ~3,000 rows
- **Resolution**: The official limit IS 5,000 rows. The 3,000 limit is a BUG (KI-208), not a product restriction. The historical resolution was incorrect.

### Conflict 3: Support Policy v2 vs v3
- v2 has different SLA times (P1 Enterprise: 1 hour vs v3: 30 minutes)
- **Resolution**: v2 is explicitly marked DEPRECATED. v3 is CURRENT effective 1 May 2026. ALWAYS use v3.

### Conflict 4: Default SLA vs Customer Agreement SLAs
- Northstar has custom SLAs (P1: 15 min vs default Enterprise 30 min)
- LumenWorks has matching SLAs to Growth defaults (P1: 2 bus hrs, P2: 4 bus hrs, P3: 2 bus days)
- **Resolution**: Per Support Policy v3 Section 1: "signed customer agreement first, then current support policy"

### Conflict 5: Default service credit vs LumenWorks agreement
- Default: eligible when pickup >2 hrs late, credit = lower of INR 500 or 10% of fee
- LumenWorks: eligible when pickup >4 hrs late, fixed INR 300
- **Resolution**: LumenWorks agreement overrides default for ACCT-002

---

## 6. SLA Risk Analysis (at snapshot 11:00)

### CRITICAL - SLA BREACHED:

**TKT-501 (ACCT-001 Northstar - P1)**
- Created: 10:30
- Northstar P1 SLA: 15 minutes
- SLA deadline: 10:45
- At snapshot: 11:00 → **BREACHED by 15 minutes**
- This is a complete production outage (all shipment creation failing)

**TKT-505 (ACCT-004 Axis Labs - P1)**
- Created: 08:30
- Enterprise default P1 SLA: 30 minutes (24x7)
- SLA deadline: 09:00
- At snapshot: 11:00 → **BREACHED by 2 hours**
- This is a security incident (API key exposure)

### AT RISK:

**TKT-504 (ACCT-001 Northstar - P2)**
- Created: 10:50
- Northstar P2 SLA: 1 hour
- SLA deadline: 11:50
- At snapshot: 11:00 → **50 minutes remaining**
- Related to known issue KI-211

---

## 7. Known Issue Correlations

| Known Issue | Tickets | Status |
|-------------|---------|--------|
| KI-208 (Bulk upload failures >3K rows) | TKT-502 (open, ACCT-002), TKT-451 (closed, ACCT-002) | Investigating |
| KI-211 (SwiftShip webhook delay) | TKT-504 (open, ACCT-001) | Monitoring |
| KI-176 (Address validation) | None currently | Resolved |

---

## 8. Sensitive Data Identified

1. **API key exposure** (TKT-505): Contains reference to production API key posted publicly. Must be handled as security incident, details should not be broadly shared.
2. **Customer contract terms**: Financial terms (fees, credits, caps) are contractually sensitive and should not leak across accounts.
3. **Internal agent names**: Rohit, Maya are internal staff. Not sensitive per se but not customer-facing.
4. **CSM information**: Priya Mehta, Arjun Rao, Neha Kapoor - internal contacts.
5. **Financial data**: Shipment fees, credit amounts per account are business-confidential.

---

## 9. Cancellation Analysis (Pre-computed for reference)

| Order | Account | Status | Booked | Cancel Req | Time Since Booking | Pickup Status | Fee Rule | Result |
|-------|---------|--------|--------|------------|-------------------|---------------|----------|--------|
| ORD-1001 | Northstar (ACCT-001) | BOOKED | 09:00 | 11:00 | 2 hours | Not picked up | **Northstar agreement: no fee for BOOKED before pickup** | Cancel with NO fee |
| ORD-1002 | Northstar (ACCT-001) | PICKED_UP | 08:10 | 10:20 | 2h 10m | Picked up at 09:35 | SOP: Do not cancel PICKED_UP. Use return-to-origin | **Cannot cancel** |
| ORD-2001 | LumenWorks (ACCT-002) | BOOKED | 09:00 | 10:15 | 75 min | Not picked up | SOP: After 30 min = INR 250 fee. No waiver in LumenWorks agreement | Cancel with INR 250 fee |
| ORD-2002 | LumenWorks (ACCT-002) | BOOKED | 04:30 | None | N/A | Missed. Carrier fault. | N/A (no cancellation requested) | Service credit analysis needed |
| ORD-3001 | Beacon Retail (ACCT-003) | BOOKED | 10:25 | 10:40 | 15 min | Not picked up | SOP: Within 30 min = no fee | Cancel with NO fee |
| ORD-4001 | Axis Labs (ACCT-004) | DELIVERED | Aug 14 14:00 | None | N/A | Delivered Aug 15 09:20 | SOP: Cannot cancel DELIVERED | N/A |

---

## 10. Service Credit Analysis for ORD-2002

- **Pickup window end**: 2026-08-16 06:30
- **At snapshot (11:00)**: 4 hours 30 minutes past window end
- **Carrier fault**: Yes
- **Customer fault**: No
- **Default policy**: Eligible if >2 hrs late with carrier fault → YES eligible
- **Default credit**: lower of INR 500 or 10% of INR 2,400 = lower of INR 500 or INR 240 = **INR 240**
- **LumenWorks agreement**: Eligible if >4 hrs late with carrier fault → YES (4.5 hrs > 4 hrs) → Fixed **INR 300**
- **Which applies?**: LumenWorks agreement overrides default → **INR 300 credit**
- **Approval needed?**: INR 300 < INR 1,000 → No manager approval needed

---

## 11. Document Version Tracking

| Document | Version | Status | Effective | Superseded By |
|----------|---------|--------|-----------|---------------|
| Support Policy | v3 | **CURRENT** | 1 May 2026 | — |
| Support Policy | v2 | **DEPRECATED** | 1 Jan 2025 | v3 |
| Cancellation & Service Credit SOP | v4 | **CURRENT** | 15 Jun 2026 | — |
| Product Operations Guide | N/A | **CURRENT** | Updated 14 Aug 2026 | — |
| Northstar Agreement | N/A | **ACTIVE** | 1 Jan 2026 – 31 Dec 2026 | — |
| LumenWorks Agreement | N/A | **ACTIVE** | 1 Mar 2026 – 28 Feb 2027 | — |
