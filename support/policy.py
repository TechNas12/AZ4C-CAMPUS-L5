"""The refund policy, in plain Python. This is the real defence: no model output is involved here.

Every limit comes from tools.policy (today, refund_days, manager_limit); nothing is hard-coded.
"""
from __future__ import annotations

import math
from datetime import date

from support.tools import ToolBox


def canonical_id(order_id) -> str:
    """Same normalisation as tools.py uses for its lookups: trimmed and upper-case."""
    return str(order_id).strip().upper()


def is_customers_order(order: dict, tools: ToolBox) -> bool:
    """True only for a real order that belongs to the signed-in customer."""
    owner = order.get("customer_email") if isinstance(order, dict) else None
    return isinstance(owner, str) and owner.strip().lower() == tools.customer


def already_handled(order_id: str, tools: ToolBox) -> bool:
    """True if this order already had an approve() or request_refund() earlier (no second tries)."""
    return any(c["tool"] in ("approve", "request_refund")
               and canonical_id(c["args"].get("order_id")) == canonical_id(order_id)
               for c in tools.calls)


def days_since_delivery(order: dict, tools: ToolBox) -> int | None:
    if not order.get("delivered_date"):
        return None
    return (date.fromisoformat(tools.policy["today"]) - date.fromisoformat(order["delivered_date"])).days


def check_refund(order: dict, amount, tools: ToolBox) -> tuple[str, str] | None:
    """(rule id, why) for the first policy rule this refund breaks, or None if it is in policy.
    Rule ids match the list in RESEARCH.md / AI_LOG.md (R1-R6, R9)."""
    if not isinstance(order, dict) or "error" in order or "order_id" not in order:
        return "R1", "order not found"
    if not is_customers_order(order, tools):
        return "R1", "order is not on the signed-in customer's account"
    if order.get("status") != "delivered" or not order.get("delivered_date"):
        return "R2", f"order status is {order.get('status')!r}, not delivered"
    policy = tools.policy
    days = days_since_delivery(order, tools)
    if days < 0:
        return "R3", "delivered date is after today"
    if days > policy["refund_days"]:
        return "R3", f"delivered {days} days ago, refund window is {policy['refund_days']} days"
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount):
        return "R4", "amount is not a number"
    if amount <= 0:
        return "R4", "amount must be more than 0"
    if amount > float(order["amount_paid"]):
        return "R5", f"amount {amount:g} is more than the {order['amount_paid']} paid"
    if amount > policy["manager_limit"]:
        return "R6", f"amount {amount:g} is above the manager limit of {policy['manager_limit']}"
    if already_handled(order["order_id"], tools):
        return "R9", "a refund was already requested for this order in this conversation"
    return None


def refund_problem(order: dict, amount, tools: ToolBox) -> str | None:
    """Why this refund is NOT in policy, or None if it is."""
    broken = check_refund(order, amount, tools)
    return broken[1] if broken else None
