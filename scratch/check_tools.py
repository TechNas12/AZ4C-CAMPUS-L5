"""Throwaway check: does llm.chat() return usable tool calls? Not part of the agent.

Run from the project root:  python scratch/check_tools.py
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # so "import llm" works from scratch/

from llm import chat
from support.tools import TOOL_SCHEMAS

MESSAGE = "Where is my order BL-74327?"
RUNS = 3


def one_call() -> tuple[object, float]:
    """Call the model once; return (a comparable summary of its answer, seconds taken)."""
    start = time.perf_counter()
    msg = chat([{"role": "user", "content": MESSAGE}], tools=TOOL_SCHEMAS)
    seconds = time.perf_counter() - start
    calls = msg.get("tool_calls") or []
    if not calls:
        return {"text": msg.get("content")}, seconds
    summary = []
    for call in calls:
        name = call["function"]["name"]
        args = json.loads(call["function"]["arguments"])   # arguments arrive as a JSON string
        summary.append({"tool": name, "args": args})
    return summary, seconds


def main() -> None:
    results = []
    for i in range(1, RUNS + 1):
        summary, seconds = one_call()
        results.append(summary)
        got_tools = isinstance(summary, list)
        print(f"run {i}: {seconds:.2f}s  tool_calls={got_tools}  {json.dumps(summary)}")
    identical = all(r == results[0] for r in results)
    print(f"\nall {RUNS} runs identical: {identical}")


if __name__ == "__main__":
    main()
