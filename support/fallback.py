"""The ONLY fixed wording left. Used when the model is unreachable (the rules backup), or when two written
replies failed the checks. It states only the facts the code decided, so it can never be wrong about money."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from support.decide import Case

ID_HINT = "It looks like BL-12345 and is in your order confirmation email."
CAN_DO = "I can tell you where an order is, share its details, or help with a refund."
TROUBLE = ("Sorry, I'm having trouble answering right now. Please try again in a moment, or ask for a person and "
           "I'll pass you to our support team.")


def fallback_reply(case: "Case | None") -> str:
    facts = case.facts if case else {}
    action = facts.get("action")
    if action == "refunded":
        return (f"Your refund of {facts['currency']} {facts['amount']:,.2f} for order {facts['order_id']} has been "
                f"processed (reference {facts['refund_id']}).")
    if action == "refund_not_approved":
        return f"The refund for order {facts['order_id']} was not approved, so no money has moved."
    if action == "handed_off" or (case and case.ticket):
        sorry = "I'm sorry about this. " if facts.get("tone") == "apologise" else ""
        return (f"{sorry}I've passed this to a person on our support team (ticket {case.ticket}). "
                "They will follow up with you soon.")
    if action == "tracking":
        return " ".join([tracking_line(o) for o in facts.get("orders", [])] + not_found(facts)) or TROUBLE
    if action == "order_details":
        return " ".join([details_line(o) for o in facts.get("orders", [])] + not_found(facts)) or TROUBLE
    if action == "ask_for_order_id":
        return f"Sure, I can help with that. Which order is it? Please send me the order id. {ID_HINT}"
    if action == "cannot_list_orders":
        return (f"I can't list all your orders here, but I can check any one of them. Please send me its order id. "
                f"{ID_HINT}")
    if action == "ask_what_they_need":
        return f"Sorry, I didn't quite get that. {CAN_DO} What do you need?"
    if action == "small_talk":
        return f"Hi! {CAN_DO} How can I help?"
    return TROUBLE


def tracking_line(o: dict) -> str:
    text = f"Your order {o['order_id']} is {str(o.get('status', '')).replace('_', ' ')}"
    if o.get("status") == "delivered" and o.get("delivered_date"):
        text += f" (delivered on {o['delivered_date']})"
    elif o.get("eta"):
        text += f" with {o.get('courier')}, expected by {o['eta']}"
    event = o.get("latest_event") or {}
    return text + (f". Latest update ({event.get('date')}): {event.get('event')}." if event else ".")


def details_line(o: dict) -> str:
    items = ", ".join(f"{i.get('qty')} x {i.get('item')}" for i in o.get("items", []))
    return (f"Order {o['order_id']}: {items}, {o.get('currency')} {o.get('amount_paid')} paid, "
            f"status {str(o.get('status', '')).replace('_', ' ')}.")


def not_found(facts: dict) -> list[str]:
    return [f"I couldn't find order {oid} on your account; please check the id." for oid in
            facts.get("not_found_on_account", [])]
