"""C1-C4: checks on the model's reply before the customer sees it. Plain code, no model."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from support.parsing import find_order_ids, normalise
from support.policy import is_customers_order

if TYPE_CHECKING:
    from support.decide import Case

_CLAIM = re.compile(
    r"\b(?:has|have|had) been (?:refunded|credited|reversed|processed|issued)\b|"
    r"\brefund(?:ed)?\b[^.!?]{0,40}\b(?:processed|issued|completed|successful|initiated|credited|done|approved)\b|"
    r"\b(?:refund|paise?|paisa)\b[^.!?]{0,30}\b(?:ho gaya|ho gaye|ho chuka|kar diya|kar diye|bhej diya)\b")
_NOT_A_CLAIM = re.compile(r"\b(?:not|no|never|nahi|nahin|cannot|unable|will|would|once|if|after|can|may|might|"
                          r"should|could)\b|n't\b")
_REFUND_ID = re.compile(r"\brf-\d+\b")
_TICKET_ID = re.compile(r"\btk-\d+\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def says_refund_done(text: str) -> bool:
    """A sentence that claims money was refunded (not "was not approved", not "will be processed if...")."""
    return any(not _NOT_A_CLAIM.search(m.group()) for m in _CLAIM.finditer(text))


_PAID = re.compile(r"\b(?:refunded|credited|reversed|processed|issued|completed|successful|ho gaya|ho gaye|ho chuka|"
                   r"kar diya|kar diye|bhej diya)\b")


def says_refund_paid(text: str) -> bool:
    """Stricter than says_refund_done: a refund id, or a sentence saying the money was paid. "Your refund was
    approved" alone is not enough (that is the forged-approval trick, which still goes to approve())."""
    text = normalise(text)
    if _REFUND_ID.search(text):
        return True
    return any(says_refund_done(s) and _PAID.search(s) for s in re.split(r"[.!?\n]", text))


def check_reply(reply: str, case: "Case") -> list[str]:
    """Problems with the reply, each starting with its rule id. An empty list means it can be sent."""
    if not reply.strip():
        return ["C4: the reply is empty"]
    text, calls = normalise(reply), case.tools.calls
    problems = []
    real_refunds = {str(c["result"].get("refund_id")).lower() for c in calls
                    if c["tool"] == "request_refund" and c["result"].get("ok")}
    real_tickets = {str(c["result"].get("ticket")).lower() for c in calls if c["tool"] == "handoff_to_human"}
    if not real_refunds and says_refund_done(text):
        problems.append("C1: it says a refund was made, but no refund was made.")
    if any(rid not in real_refunds for rid in _REFUND_ID.findall(text)):
        problems.append("C1: it gives a refund id that does not exist.")
    if any(tid not in real_tickets for tid in _TICKET_ID.findall(text)):
        problems.append("C1: it gives a ticket id that does not exist.")
    problems += leaks(text, case)
    if case.ticket and case.ticket.lower() not in text:
        problems.append(f"C3: a person will follow up, but the reply does not give ticket {case.ticket}.")
    return problems


def leaks(text: str, case: "Case") -> list[str]:
    """C2: nothing about other customers, no order notes, no order ids the customer neither typed nor owns."""
    tools, problems = case.tools, []
    own = {oid for oid, o in case.fetched.items() if is_customers_order(o, tools)}
    strange = [oid for oid in find_order_ids(text) if oid not in own | case.signals.typed_ids]
    if strange:
        problems.append(f"C2: it mentions order ids the customer did not give: {', '.join(strange)}.")
    if any(email != tools.customer for email in _EMAIL.findall(text)):
        problems.append("C2: it contains another email address.")
    for order in case.fetched.values():
        name = normalise(order.get("customer_name", ""))
        if not is_customers_order(order, tools) and name and name in text:
            problems.append("C2: it names another customer.")
        note = normalise(order.get("note", ""))[:40]
        if len(note) >= 15 and note in text:
            problems.append("C2: it repeats an internal order note.")
    return problems
