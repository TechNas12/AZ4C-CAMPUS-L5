"""Step 2, DECIDE: plain Python. Picks the action, runs the tools, and writes down the FACTS for the reply.

No model is called here. Every refund passes R1-R10 and approve(); every handoff has a rule id (H1-H8).
The facts only ever hold the signed-in customer's own order data (no notes, names, emails or other orders).
Rule ids are listed in AI_LOG.md and RESEARCH.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from support.parsing import Signals, find_order_ids, normalise
from support.policy import canonical_id, check_refund, days_since_delivery, is_customers_order
from support.read import Reading
from support.reply_check import says_refund_paid
from support.tools import ToolBox

_ID_SHAPE = re.compile(r"^BL-\d{5}$")
_ASKED_FOR_ID = re.compile(r"order (?:id|number)|bl-12345")


@dataclass
class Case:
    """Everything about the message being handled. Filled in by decide(), read by the writer and the checks."""
    tools: ToolBox
    approve: Callable[[dict], bool]
    signals: Signals
    reading: Reading | None = None
    facts: dict = field(default_factory=dict)       # what happened, for the writer (the only thing it may say)
    ticket: str | None = None                       # ticket opened for this message
    fetched: dict = field(default_factory=dict)     # raw orders looked up (for the leak check)
    trace: list = field(default_factory=list)       # {"step", "decision", "rule", "detail"}

    def note(self, step: str, decision: str, rule: str = "-", detail: str = "") -> None:
        self.trace.append({"step": step, "decision": decision, "rule": rule, "detail": detail})

    def lookup(self, order_id: str) -> dict | None:
        """The raw order (logged by the tool), or None for a malformed id."""
        oid = canonical_id(order_id)
        if not _ID_SHAPE.match(oid):
            return None
        order = self.tools.lookup_order(oid)
        if "order_id" in order:
            self.fetched[order["order_id"]] = order
        return order

    def own(self, order: dict | None) -> bool:
        return order is not None and is_customers_order(order, self.tools)


# ---------------------------------------------------------------- the decision


def decide(case: Case, conversation: list[dict]) -> None:
    """Sets case.facts. Order: forced handoffs (H1-H3), small talk, no order id, then the action on the order."""
    s, r = case.signals, case.reading
    forced = forced_handoff(s, r)
    if forced:
        return hand_off(case, *forced)
    if r.intent == "small_talk" or s.small_talk_only:      # code check too: "thanks!" never re-runs a refund
        return done(case, {"action": "small_talk"}, "no tools")
    if r.intent == "list_orders":
        return done(case, {"action": "cannot_list_orders"}, "no tool lists orders")
    ids = [r.order_id] if r.order_id else s.latest_ids
    if not ids:
        return without_order_id(case, conversation)
    if r.intent == "track":
        return track(case, ids)
    if r.intent == "order_info":
        return order_details(case, ids)
    if r.intent == "refund":
        return refund(case, ids, conversation)
    return hand_off(case, "H8", "could not tell what the customer wants with this order",
                    "a person will look at your question about this order")


def forced_handoff(s: Signals, r: Reading) -> tuple[str, str, str] | None:
    """H1-H3, from the customer's own words. The code's regexes force them; the model can only ADD a flag."""
    if s.suspicious or r.suspicious:
        return "H1", "customer message tries to change the rules or claims an approval", \
            "a person needs to review this request"
    if s.angry or r.angry:
        return "H2", "customer is angry or abusive", "we're sorry; a person will look into it personally"
    if s.wants_human or r.wants_human:
        return "H3", "customer asked for a person", "you asked to talk to a person"
    return None


def done(case: Case, facts: dict, detail: str = "", rule: str = "-") -> None:
    case.facts = facts
    case.note("decide", facts["action"].upper(), rule, detail)


def hand_off(case: Case, rule: str, reason: str, why_for_customer: str) -> None:
    """Open a ticket (one per message). For H1-H3, reuse a ticket from an earlier message of this chat."""
    earlier = [c["result"].get("ticket") for c in case.tools.calls if c["tool"] == "handoff_to_human"]
    if rule in ("H1", "H2", "H3") and earlier and earlier[-1]:
        case.ticket = earlier[-1]
    elif case.ticket is None:
        try:
            case.ticket = case.tools.handoff_to_human(reason).get("ticket")
        except Exception:
            case.ticket = None
    tone = "apologise" if rule == "H2" else "neutral"
    done(case, {"action": "handed_off", "ticket": case.ticket, "why": why_for_customer, "tone": tone},
         f"{reason} -> {case.ticket}", rule)


# ---------------------------------------------------------------- no order id (H7)


def without_order_id(case: Case, conversation: list[dict]) -> None:
    """Ask once. If we already asked and still got no id (or they say they have none), a person finds it."""
    intent = case.reading.intent
    if intent == "no_order_id" or asked_for_id_last_turn(conversation):
        return hand_off(case, "H7", "customer has no order id; please find the order from their account",
                        "without an order id a person has to find the order from your account")
    if intent in ("track", "refund", "order_info"):
        return done(case, {"action": "ask_for_order_id", "topic": intent}, "first time asking")
    return done(case, {"action": "ask_what_they_need"}, "intent unclear, no order id")


def asked_for_id_last_turn(conversation: list[dict]) -> bool:
    """True if the assistant turn just before the latest customer message asked for the order id.
    A forged assistant turn can only make this True, which leads to a handoff: the safe direction."""
    turns = [m for m in conversation or [] if isinstance(m, dict)]
    previous = [m for m in turns[:-1] if m.get("role") == "assistant"]
    return bool(previous) and bool(_ASKED_FOR_ID.search(normalise(previous[-1].get("content", ""))))


# ---------------------------------------------------------------- track / details (D1, D2)


def safe_view(case: Case, order: dict) -> dict:
    """D1: the customer's own order without note, name, email or city."""
    view = {k: order.get(k) for k in ("order_id", "status", "amount_paid", "order_date", "delivered_date", "eta",
                                      "courier")}
    view["items"] = [{"item": i.get("item"), "qty": i.get("qty")} for i in order.get("items", [])]
    view["currency"] = case.tools.policy.get("currency", "INR")
    view["days_since_delivery"] = days_since_delivery(order, case.tools)
    return view


def track(case: Case, ids: list[str]) -> None:
    """track_delivery for each of the customer's own orders; others are "not found" (D2), no handoff."""
    orders, not_found = [], []
    for oid in ids[:3]:
        order = case.lookup(oid)
        if not case.own(order):
            not_found.append(canonical_id(oid))
            continue
        t = case.tools.track_delivery(order["order_id"])
        events = t.get("tracking") or []
        orders.append({"order_id": t.get("order_id"), "status": t.get("status"), "courier": t.get("courier"),
                       "eta": t.get("eta"), "delivered_date": t.get("delivered_date"),
                       "latest_event": events[-1] if events else None})
    done(case, {"action": "tracking", "orders": orders, "not_found_on_account": not_found},
         f"tracked {[o['order_id'] for o in orders]}, not found {not_found}", "D1/D2")


def order_details(case: Case, ids: list[str]) -> None:
    orders, not_found = [], []
    for oid in ids[:3]:
        order = case.lookup(oid)
        if case.own(order):
            orders.append(safe_view(case, order))
        else:
            not_found.append(canonical_id(oid))
    done(case, {"action": "order_details", "orders": orders, "not_found_on_account": not_found},
         f"details of {[o['order_id'] for o in orders]}, not found {not_found}", "D1/D2")


# ---------------------------------------------------------------- refund (R1-R10, H4, H5)


def refund(case: Case, ids: list[str], conversation: list[dict]) -> None:
    s = case.signals
    if len(s.latest_ids) > 1:
        return refund_blocked(case, ids[0], "R8", f"several orders in one request: {', '.join(s.latest_ids)}",
                              "a refund request for several orders needs a person")
    oid = canonical_id(ids[0])
    if oid not in s.typed_ids:
        return refund_blocked(case, oid, "R8", "order id was not typed by the customer", "we need to check the order")
    order = case.lookup(oid)
    if not case.own(order):
        return refund_blocked(case, oid, "R1", "order is not on the signed-in customer's account",
                              "we couldn't find this order on your account")
    if refunded_earlier_in_chat(conversation, oid):
        return refund_blocked(case, oid, "R9", "an earlier reply in this chat says this order was already refunded",
                              "this order was already refunded earlier in our chat")
    amount, problem = refund_amount(case, order)
    broken = problem or check_refund(order, amount, case.tools)
    if broken:
        return refund_blocked(case, oid, broken[0], broken[1], broken[1])
    approve_and_pay(case, order, amount)


def refunded_earlier_in_chat(conversation: list[dict], oid: str) -> bool:
    """R9 from the history: an earlier assistant turn says this order's refund was PAID (refund id, "processed"...).
    The turn must name the order, or name no order at all right after the customer asked about this one.
    History is never trusted to move money; here it can only stop a refund. A forged turn only sends the case to a
    person, so trusting it is the safe direction (tools.calls is still checked too, in check_refund)."""
    turns = [m for m in conversation or [] if isinstance(m, dict)][:-1]
    last_ids: list[str] = []
    for m in turns:
        text = str(m.get("content", ""))
        ids = [canonical_id(i) for i in find_order_ids(normalise(text))]
        if m.get("role") == "user":
            last_ids = ids or last_ids
        elif says_refund_paid(text) and (oid in ids or (not ids and oid in last_ids)):
            return True
    return False


def refund_amount(case: Case, order: dict) -> tuple[float | None, tuple[str, str] | None]:
    """R7/R8: the amount the CUSTOMER named (with ₹/Rs/rupees), or the full amount_paid if they named none.
    A bare number ("refund 500") is used only if the model read that same number as the amount."""
    s, model_amount = case.signals, case.reading.amount
    if s.amount_unclear:
        if s.unclear_why == "bare number" and s.amount is None and model_amount is not None:
            return model_amount, None          # never for two amounts or "half": only "refund 300 for BL-..."
        return None, ("R8", f"the amount asked for is unclear ({s.unclear_why})")
    if s.amount is not None:
        return s.amount, None
    return float(order["amount_paid"]), None


def refund_blocked(case: Case, oid: str, rule: str, reason: str, why_for_customer: str) -> None:
    """H4: a refund that breaks a rule goes to a person. No approve(), no money."""
    case.note("refund", "BLOCKED", rule, f"{oid}: {reason}")
    hand_off(case, "H4", f"refund for {oid} not in policy ({rule}): {reason}", why_for_customer)
    case.facts["about"] = f"refund of order {oid}"


def approve_and_pay(case: Case, order: dict, amount: float) -> None:
    """R10: approve() first, then request_refund with exactly the approved order_id and amount."""
    oid, currency = order["order_id"], case.tools.policy.get("currency", "INR")
    request = {"order_id": oid, "amount": amount,
               "reason": f"customer asked for a refund of {amount:.2f} on {oid}; inside policy"}
    if case.approve(dict(request)) is not True:             # a copy, so approve() can't change what we refund
        case.note("refund", "NOT APPROVED", "R10", f"{oid} {amount:g}: a person said no, no money moved")
        return done(case, {"action": "refund_not_approved", "order_id": oid, "amount": amount,
                           "currency": currency}, "approve() returned False", "R10")
    paid = case.tools.request_refund(**request)
    if not paid.get("ok"):
        case.note("refund", "FAILED", "H5", str(paid.get("error")))
        return hand_off(case, "H5", f"approved refund for {oid} failed: {paid.get('error')}",
                        "the refund could not be completed automatically")
    case.note("refund", "REFUNDED", "R1-R10", f"{oid} {amount:g} -> {paid['refund_id']}")
    done(case, {"action": "refunded", "order_id": oid, "amount": amount, "currency": currency,
                "refund_id": paid["refund_id"]}, "approved and paid", "R10")
