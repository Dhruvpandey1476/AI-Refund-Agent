"""
tools.py
--------
Deterministic "tools" the LLM agent can call. These are plain Python functions —
the policy validation logic is NOT left to the LLM's judgement. The LLM decides
WHEN to call a tool and how to phrase the response to the customer, but the actual
eligibility decision is computed in code (check_refund_policy), exactly like a real
production support agent would delegate rule enforcement to a backend system rather
than trusting model judgement for money-moving decisions.
"""

import json
import os
from datetime import datetime, date

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
CRM_PATH = os.path.join(DATA_DIR, "crm_database.json")

# "Today" is pinned so the demo is reproducible regardless of when it's run.
TODAY = date(2026, 6, 19)

REFUND_WINDOWS_DAYS = {
    "electronics": 15,
    "fashion": 30,
    "home": 30,
    "fitness": 30,
    "gift_card": 0,  # never eligible via window; handled by final_sale-style rule below
}

HIGH_VALUE_THRESHOLD = 500.0

# In-memory "database" — loaded once, mutated during the session to simulate
# refunds being processed (already_refunded flips to True).
with open(CRM_PATH) as f:
    _DB = json.load(f)

_CUSTOMERS_BY_EMAIL = {c["email"].lower(): c for c in _DB["customers"]}
_ORDERS_BY_ID = {}
for c in _DB["customers"]:
    for o in c["orders"]:
        _ORDERS_BY_ID[o["order_id"]] = {"order": o, "customer": c}


def _days_between(d1: str, d2: date) -> int:
    return (d2 - datetime.strptime(d1, "%Y-%m-%d").date()).days


def lookup_customer(email: str) -> dict:
    """Find a customer profile by email address."""
    customer = _CUSTOMERS_BY_EMAIL.get(email.strip().lower())
    if not customer:
        return {"found": False, "message": f"No customer found with email '{email}'."}
    public_view = {
        "found": True,
        "customer_id": customer["customer_id"],
        "name": customer["name"],
        "email": customer["email"],
        "join_date": customer["join_date"],
        "orders": [
            {
                "order_id": o["order_id"],
                "item": o["item"],
                "amount": o["amount"],
                "status": o["status"],
            }
            for o in customer["orders"]
        ],
    }
    # NOTE: risk_flag is intentionally NOT returned to the LLM-visible layer here to
    # avoid it leaking into customer-facing text. check_refund_policy uses it internally.
    return public_view


def get_order_details(order_id: str) -> dict:
    """Fetch full details for a specific order id."""
    entry = _ORDERS_BY_ID.get(order_id.strip().upper())
    if not entry:
        return {"found": False, "message": f"No order found with id '{order_id}'."}
    o = entry["order"]
    return {
        "found": True,
        "order_id": o["order_id"],
        "item": o["item"],
        "category": o["category"],
        "amount": o["amount"],
        "order_date": o["order_date"],
        "delivery_date": o["delivery_date"],
        "status": o["status"],
        "final_sale": o["final_sale"],
        "damaged_or_defective": o["damaged_or_defective"],
        "already_refunded": o["already_refunded"],
        "customer_id": entry["customer"]["customer_id"],
        "customer_name": entry["customer"]["name"],
    }


def check_refund_policy(order_id: str, customer_reason: str = "") -> dict:
    """
    Deterministically evaluate an order against the strict refund policy.
    Returns one of: APPROVE, DENY, ESCALATE, plus the specific rule that applied.
    This is the core rule-validation tool — the LLM must call this before deciding
    anything, and must not contradict its verdict.
    """
    entry = _ORDERS_BY_ID.get(order_id.strip().upper())
    if not entry:
        return {"verdict": "DENY", "rule": "ORDER_NOT_FOUND",
                 "explanation": f"No order found with id '{order_id}'."}

    o = entry["order"]
    customer = entry["customer"]

    if o["status"] != "delivered":
        return {"verdict": "DENY", "rule": "RULE_1_NOT_DELIVERED",
                 "explanation": f"Order status is '{o['status']}', not 'delivered'. "
                                 f"Refunds can only be processed after delivery."}

    if o["already_refunded"]:
        return {"verdict": "DENY", "rule": "RULE_5_ALREADY_REFUNDED",
                 "explanation": "This order has already been refunded once. "
                                 "Duplicate refunds are not permitted."}

    if o["final_sale"] or o["category"] == "gift_card":
        return {"verdict": "DENY", "rule": "RULE_4_NON_REFUNDABLE",
                 "explanation": "This item is final sale / a digital gift card and is "
                                 "non-refundable under all circumstances."}

    window_days = REFUND_WINDOWS_DAYS.get(o["category"], 30)
    days_since_delivery = _days_between(o["delivery_date"], TODAY)
    within_window = days_since_delivery <= window_days

    if not within_window and not o["damaged_or_defective"]:
        return {"verdict": "DENY", "rule": "RULE_2_WINDOW_EXPIRED",
                 "explanation": f"The {window_days}-day refund window for "
                                 f"'{o['category']}' items expired "
                                 f"{days_since_delivery - window_days} day(s) ago "
                                 f"(delivered {o['delivery_date']}), and the item was "
                                 f"not reported as damaged or defective."}

    if customer["risk_flag"] == "high":
        return {"verdict": "ESCALATE", "rule": "RULE_7_HIGH_RISK_CUSTOMER",
                 "explanation": "This account requires manual review before any refund "
                                 "can be approved."}

    if o["amount"] > HIGH_VALUE_THRESHOLD:
        return {"verdict": "ESCALATE", "rule": "RULE_6_HIGH_VALUE",
                 "explanation": f"Order amount ${o['amount']:.2f} exceeds the "
                                 f"${HIGH_VALUE_THRESHOLD:.0f} auto-approval threshold "
                                 f"and requires human sign-off."}

    reason_note = " (reported damaged/defective — window waived)" if o["damaged_or_defective"] else ""
    return {"verdict": "APPROVE", "rule": "RULE_9_AUTO_APPROVE",
             "explanation": f"All auto-approval conditions met{reason_note}. "
                             f"Eligible for a full refund of ${o['amount']:.2f}."}


def process_refund(order_id: str, decision_reason: str) -> dict:
    """
    Actually mark an order as refunded. Must ONLY be called after check_refund_policy
    returned verdict=APPROVE for this order_id. Re-validates internally as a safety net.
    """
    verdict = check_refund_policy(order_id)
    if verdict["verdict"] != "APPROVE":
        return {"success": False,
                 "message": f"Refusing to process refund — policy check did not return "
                             f"APPROVE (got {verdict['verdict']} / {verdict['rule']}). "
                             f"This call was blocked by the backend safety check."}

    entry = _ORDERS_BY_ID[order_id.strip().upper()]
    entry["order"]["already_refunded"] = True
    return {
        "success": True,
        "order_id": order_id,
        "amount_refunded": entry["order"]["amount"],
        "message": f"Refund of ${entry['order']['amount']:.2f} processed for order "
                    f"{order_id}. Reason logged: {decision_reason}",
    }


def escalate_to_human(order_id: str, reason: str) -> dict:
    """Hand the case off to a human agent for manual review."""
    entry = _ORDERS_BY_ID.get(order_id.strip().upper())
    label = entry["order"]["item"] if entry else order_id
    return {
        "success": True,
        "ticket_id": f"ESC-{order_id.strip().upper()}",
        "message": f"Case for '{label}' (order {order_id}) escalated to a human agent. "
                    f"Reason: {reason}. The customer has been informed someone will "
                    f"follow up within 24 hours.",
    }


# ---- OpenAI/Groq-style tool schema definitions, used by agent.py ----
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_customer",
            "description": "Look up a customer's profile and order summary by email address.",
            "parameters": {
                "type": "object",
                "properties": {"email": {"type": "string", "description": "Customer email address"}},
                "required": ["email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": "Get full details for a specific order id (item, amount, dates, status, flags).",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "e.g. ORD1001"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_refund_policy",
            "description": "Deterministically validate an order against the strict refund policy. "
                            "ALWAYS call this before approving, denying, or escalating any refund. "
                            "Returns a verdict (APPROVE/DENY/ESCALATE) and the specific rule that applied.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "customer_reason": {"type": "string", "description": "Why the customer says they want a refund"},
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "process_refund",
            "description": "Actually process/issue the refund for an order. Only call this after "
                            "check_refund_policy has returned verdict=APPROVE for the same order_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "decision_reason": {"type": "string", "description": "Short justification for the audit log"},
                },
                "required": ["order_id", "decision_reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_human",
            "description": "Escalate the case to a human agent (used for high-value or high-risk holds).",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["order_id", "reason"],
            },
        },
    },
]

TOOL_IMPLEMENTATIONS = {
    "lookup_customer": lookup_customer,
    "get_order_details": get_order_details,
    "check_refund_policy": check_refund_policy,
    "process_refund": process_refund,
    "escalate_to_human": escalate_to_human,
}
