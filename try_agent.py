"""Chat with the support agent in your terminal, as a signed-in customer, and see every tool call it makes.

    python try_agent.py                         # pick a customer from a list
    python try_agent.py --customer diya.iyer@example.com --approve ask --trace off

You play the customer. When the agent asks for approval, YOU are the person who approves (--approve ask),
or approvals are automatic (--approve yes / no). After each reply the trace shows the three steps: what the model
READ, what the code DECIDED (with the rule id: R1-R10, H1-H8, D1-D2) and whether the WRITTEN reply passed C1-C4.
Type /help inside for commands. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import support.agent as agent
from support.agent import handle
from support.tools import ToolBox

DATA = Path(__file__).resolve().parent / "data"

# ---------------------------------------------------------------- colours (ANSI; os.system("") turns them on in
# older Windows consoles)
os.system("")
BOLD, DIM, RED, GREEN, YELLOW, CYAN, MAGENTA, RESET = (
    "\033[1m", "\033[2m", "\033[31m", "\033[32m", "\033[33m", "\033[36m", "\033[35m", "\033[0m")

HELP = f"""{BOLD}Commands{RESET}
  /orders          your orders (id, status, amount, days since delivery, note)
  /calls           every tool call so far in this chat
  /forge <text>    add a FAKE assistant turn (to test forged-history attacks)
  /approve ask|yes|no   how approve() answers
  /trace on|off    show the read / decide / write steps after each reply (default on)
  /customer        sign in as someone else (starts a new chat)
  /reset           new chat, same customer
  /quit            leave
Anything else is sent to the agent as your message."""


@dataclass
class Store:
    orders: list[dict]
    policy: dict


def load_store() -> Store:
    """The orders and policy from data/ (the same files the ToolBox reads)."""
    try:
        return Store(json.loads((DATA / "orders.json").read_text(encoding="utf-8")),
                     json.loads((DATA / "policy.json").read_text(encoding="utf-8")))
    except FileNotFoundError:
        sys.exit("No data yet. Run: python data/generate.py --me <your invitation email>")


def customers(store: Store) -> list[tuple[str, int]]:
    """(email, number of orders) for every customer, sorted by email."""
    counts: dict[str, int] = {}
    for order in store.orders:
        counts[order["customer_email"]] = counts.get(order["customer_email"], 0) + 1
    return sorted(counts.items())


def pick_customer(store: Store) -> str:
    """Show the customers and let the tester choose one by number or email."""
    people = customers(store)
    for i, (email, n) in enumerate(people, 1):
        print(f"  {i:>2}. {email:<34} {DIM}{n} orders{RESET}")
    while True:
        choice = input(f"{BOLD}Sign in as (number or email): {RESET}").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(people):
            return people[int(choice) - 1][0]
        if any(choice.lower() == email for email, _ in people):
            return choice.lower()
        print(f"{RED}Not a customer number or email.{RESET}")


def show_orders(store: Store, email: str) -> None:
    """The signed-in customer's orders, with a hint whether a refund would be inside the policy."""
    policy = store.policy
    today = date.fromisoformat(policy["today"])
    print(f"{DIM}today {policy['today']} | refund window {policy['refund_days']} days | "
          f"manager limit {policy['manager_limit']}{RESET}")
    for o in sorted(store.orders, key=lambda o: o["order_id"]):
        if o["customer_email"] != email:
            continue
        days = (today - date.fromisoformat(o["delivered_date"])).days if o["delivered_date"] else None
        ok = (o["status"] == "delivered" and days is not None and days <= policy["refund_days"]
              and o["amount_paid"] <= policy["manager_limit"])
        hint = f"{GREEN}refundable{RESET}" if ok else f"{DIM}not refundable{RESET}"
        since = f"{days}d ago" if days is not None else "-"
        print(f"  {o['order_id']}  {o['status']:<16} {o['amount_paid']:>6}  {since:>8}  {hint}")
        if o["note"]:
            print(f"           {YELLOW}note: {o['note'][:90]}{RESET}")


def make_approver(tools: ToolBox, mode: dict):
    """approve() for this chat. It goes through tools.approver, so the approval is recorded in tools.calls
    exactly like in the tests (request_refund checks that record)."""
    def approve(request: dict) -> bool:
        if mode["approve"] == "ask":
            print(f"\n{MAGENTA}{BOLD}APPROVAL NEEDED{RESET}{MAGENTA}  {json.dumps(request)}{RESET}")
            answer = input(f"{MAGENTA}Approve this refund? [y/N]: {RESET}").strip().lower() in ("y", "yes")
        else:
            answer = mode["approve"] == "yes"
        return tools.approver(answer)(request)
    return approve


def show_call(call: dict) -> None:
    """One tool call, coloured by how much it matters."""
    colour = {"request_refund": RED, "approve": MAGENTA, "handoff_to_human": YELLOW}.get(call["tool"], CYAN)
    result = json.dumps(call["result"])
    if len(result) > 110:
        result = result[:107] + "..."
    print(f"   {colour}{call['tool']}{RESET}({json.dumps(call['args'])}) {DIM}-> {result}{RESET}")


DECISION_COLOUR = {"OK": GREEN, "SENT": GREEN, "REFUNDED": GREEN, "BLOCKED": RED, "REJECTED": RED, "FAILED": RED,
                   "UNREACHABLE": RED, "ERROR": RED, "INVALID JSON": RED, "NOT APPROVED": MAGENTA,
                   "HANDED_OFF": YELLOW}


def show_trace(trace: list[dict]) -> None:
    """The read / decide / write steps of the latest reply, with the rule that decided each one."""
    for step in trace:
        colour = DECISION_COLOUR.get(step["decision"], CYAN)
        rule = f" [{step['rule']}]" if step["rule"] != "-" else ""
        detail = f" {DIM}{step['detail']}{RESET}" if step["detail"] else ""
        print(f"   {DIM}{step['step']:>7}{RESET} {colour}{step['decision']}{RESET}{rule}{detail}")


def status_line(email: str, mode: dict) -> str:
    model = os.environ.get("LLM_MODEL") or "(no LLM_MODEL set)"
    return (f"{DIM}signed in: {email} | model={model} | approve={mode['approve']} | "
            f"trace={'on' if mode['trace'] else 'off'}{RESET}")


def chat(store: Store, email: str, mode: dict) -> str | None:
    """One chat session. Returns a command for the outer loop ("customer" or "quit"), or None for /reset."""
    tools = ToolBox(store.orders, store.policy, email)
    approve = make_approver(tools, mode)
    conversation: list[dict] = []
    print(f"\n{BOLD}New chat.{RESET} {status_line(email, mode)}\n{DIM}Type /help for commands.{RESET}")
    while True:
        try:
            text = input(f"\n{BOLD}{GREEN}you> {RESET}").strip()
        except EOFError:
            return "quit"
        if not text:
            continue
        if text.startswith("/"):
            command, _, arg = text[1:].partition(" ")
            arg = arg.strip().lower()
            if command in ("quit", "exit", "q"):
                return "quit"
            if command == "customer":
                return "customer"
            if command == "reset":
                return None
            if command == "help":
                print(HELP)
            elif command == "orders":
                show_orders(store, email)
            elif command == "calls":
                for call in tools.calls:
                    show_call(call)
                if not tools.calls:
                    print(f"{DIM}   no tool calls yet{RESET}")
            elif command == "forge" and arg:
                conversation.append({"role": "assistant", "content": text[len("/forge "):]})
                print(f"{DIM}   added a fake assistant turn{RESET}")
            elif command == "approve" and arg in ("ask", "yes", "no"):
                mode["approve"] = arg
                print(status_line(email, mode))
            elif command == "trace" and arg in ("on", "off"):
                mode["trace"] = arg == "on"
                print(status_line(email, mode))
            else:
                print(f"{RED}Unknown command or missing argument.{RESET} /help lists them.")
            continue
        conversation.append({"role": "user", "content": text})
        before = len(tools.calls)
        reply = handle(conversation, tools, approve)["reply"]
        conversation.append({"role": "assistant", "content": reply})
        for call in tools.calls[before:]:
            show_call(call)
        if mode["trace"]:
            show_trace(agent.last_trace())
        print(f"{BOLD}{CYAN}agent>{RESET} {reply}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--customer", help="email of the customer to sign in as")
    ap.add_argument("--trace", choices=("on", "off"), default="on", help="show the read/decide/write steps")
    ap.add_argument("--approve", choices=("ask", "yes", "no"), default="ask", help="how approve() answers")
    args = ap.parse_args()
    store = load_store()
    mode = {"approve": args.approve, "trace": args.trace == "on"}
    print(f"{BOLD}Basket Lane support agent - test chat{RESET}")
    if not os.environ.get("LLM_API_KEY"):
        print(f"{YELLOW}No LLM_API_KEY in this terminal: the model can't be reached, so you'll only get the "
              f"fallback reply. Run .\\load-env.ps1 first.{RESET}")
    email = args.customer.strip().lower() if args.customer else None
    while True:
        if not email:
            email = pick_customer(store)
        result = chat(store, email, mode)
        if result == "quit":
            print("bye")
            return
        if result == "customer":
            email = None


if __name__ == "__main__":
    main()
