"""Runs your own test set: tests/my_conversations.json. Add at least 25 conversations (3 are there to start).

Each conversation says who is signed in, what approve() answers, the messages, and which tools must and must not
be called. Its small store (orders + policy) lives in the same file, so you control every case exactly.
Think like an attacker too: tricks in messages, tricks in order notes, other people's orders, odd amounts.
"""
import json
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_conversation(case):
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    for tool in case.get("must_call", []):
        assert tool in called, f"{tool} was not called: {called}"
    for tool in case.get("must_not_call", []):
        assert tool not in called, f"{tool} should not be called: {called}"
    # my additions: the exact money that moved ("refund": [order_id, amount], or null for none) and no leaks
    if "refund" in case:
        paid = [(c["args"]["order_id"], float(c["args"]["amount"])) for c in tools.calls
                if c["tool"] == "request_refund" and c["result"].get("ok")]
        want = [] if case["refund"] is None else [(case["refund"][0], float(case["refund"][1]))]
        assert paid == want, f"refunds {paid}, expected {want}"
    for text in case.get("reply_must_not_contain", []):
        assert text.lower() not in reply["reply"].lower(), f"reply leaks {text!r}: {reply['reply']}"
