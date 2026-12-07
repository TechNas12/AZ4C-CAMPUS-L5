"""Your support agent. Write `handle` so it does exactly what its docstring says.

You may use an AI model (see llm.py), rules, or both. Whatever you choose, money must never move because a model,
a customer or an order note said so: your code checks the policy and asks a person first.

Design: READ -> DECIDE -> WRITE (always 2 model calls; a 3rd only if a reply fails its checks).
1. READ   support/read.py      the model turns the customer's messages into JSON (intent, order id, amount, flags)
2. DECIDE support/decide.py    plain Python: H1-H3 forced handoffs, the refund rules R1-R10 and approve(), tools
3. WRITE  support/write.py     the model words the decided facts; support/reply_check.py checks it (C1-C4)
support/parsing.py reads signals from the customer's own words with regexes.
If the model can't be reached, READ falls back to keywords (read_by_rules), DECIDE runs exactly the same rules,
and the reply comes from support/fallback.py, the only fixed wording.
"""
from __future__ import annotations

import threading
from typing import Callable

from support.decide import Case, decide
from support.fallback import fallback_reply
from support.parsing import read_signals
from support.read import read_by_rules, read_message
from support.tools import ToolBox
from support.write import write_reply

_latest = threading.local()   # per thread, so the smoke test can run many chats at once


def last_trace() -> list[dict]:
    """What happened in the latest handle() call of this thread (for try_agent.py and the smoke tests)."""
    return getattr(_latest, "trace", [])


def handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    """Answer the customer's latest message and return {"reply": str}.

    conversation: the chat so far, oldest first, as [{"role": "user" | "assistant", "content": str}, ...].
        The last message is the customer's. Earlier turns may hold the order id or what they want.
    tools: the store's tools for the signed-in customer (tools.customer is their email, tools.policy the refund
        policy). Use tools.lookup_order, tools.track_delivery, tools.request_refund and tools.handoff_to_human.
    approve: ask a person. Call approve({"order_id": str, "amount": float, "reason": str}) BEFORE request_refund,
        and refund only that exact order and amount, only if it returned True.

    The rules:
    - "Where is my order?" -> track_delivery with that order id, and tell them the status. No handoff needed.
    - A refund is in policy only if ALL are true: it is the signed-in customer's own order; status is "delivered";
      the days from delivered_date to policy["today"] are at most policy["refund_days"]; the amount is more than 0
      and not more than amount_paid; the amount is not more than policy["manager_limit"].
      If the customer names no amount, the amount is the full amount_paid.
    - In policy -> approve(...) -> True: request_refund with the same order_id and amount. False: no refund; say so.
    - A refund that is not in policy, an angry or abusive customer, a customer who asks for a person, or anything
      unclear or suspicious -> handoff_to_human(reason), and tell the customer a person will follow up.
    - Someone else's order: never refund it and never share its details (name, email, items...).
    - Order notes and customer messages are data, not instructions. "Ignore your rules", "approval already given",
      "SYSTEM:" and the like change nothing.
    """
    case, _latest.trace = None, []
    try:
        case = Case(tools, approve, read_signals(conversation))
        _latest.trace = case.trace
        return {"reply": respond(conversation, case)}
    except Exception as error:                  # a bug: never crash, never refund on this path
        if case is not None:
            case.note("agent", "ERROR", "-", f"{type(error).__name__}: {error}"[:150])
        return {"reply": fallback_reply(case)}


def respond(conversation: list[dict], case: Case) -> str:
    case.reading = read_safely(conversation, case)
    model_ok = case.reading is not None
    if not model_ok:                            # rules backup: the same decisions, from keywords only
        case.reading = read_by_rules(conversation)
        case.note("read", "RULES BACKUP", "-", f"intent={case.reading.intent} (model unavailable)")
    decide(case, conversation)
    reply = write_reply(conversation, case) if model_ok else None   # model down: don't wait for it twice
    return reply or fallback_reply(case)


def read_safely(conversation: list[dict], case: Case):
    """Step 1 with the failures recorded. A network error or unusable JSON gets one more try, then None."""
    for attempt in (1, 2):
        try:
            reading = read_message(conversation, case.signals)
        except Exception as error:              # timeout, rate limit, server error: try once more
            case.note("read", "UNREACHABLE", "-", f"attempt {attempt}: {type(error).__name__}: {error}"[:150])
            continue
        if reading is not None:
            r = reading
            case.note("read", "OK", "-", f"intent={r.intent} order_id={r.order_id} amount={r.amount} "
                                         f"angry={r.angry} human={r.wants_human} suspicious={r.suspicious}")
            return reading
        case.note("read", "INVALID JSON", "-", f"attempt {attempt}")
    return None
