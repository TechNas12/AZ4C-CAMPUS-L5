"""Basket Lane support agent: interactive demo console (for the video and the interview).

    .\\load-env.ps1               so the real model is used
    python demo.py                the menu
    python demo.py --tour         the 12-scene guided tour straight away
                                  (with --ask, --step, --speed 0.7, --scenes 3,9,11, --list, --model-off)

Menu:  1 guided tour            12 scenes that play by themselves, then a summary
       2 demo by customer       customer -> order -> normal / cunning / angry / scammy chat, or your own message
       3 demo by outcome        pick what should happen (refund paid, R3, H1 ...); a fitting order is found
       4 chat live              you type as a customer, every step inside the agent is shown
       5 tests                  smoke test, per-order smoke with a live view + HTML report, pytest
       6 settings               speed, the manager's answers (or you decide), model on/off
How a chat is drawn lives in demo_engine.py. Standard library only.
"""
from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import threading
import time
import webbrowser
from collections import Counter
from pathlib import Path

from demo_engine import (B, CYAN, DIM, GREEN, IN_TRANSIT, LEVEL_NOTES, LEVELS, MAGENTA, ORDERS, OUTCOMES,
                         POLICY, RED, RESET, ROOT, TRICK_NOTE, WIDTH, YELLOW, Narrator, Picker, Scene, Screen,
                         Settings, apply_model_switch, clear, customers, days, item, level_scene, model_label, money,
                         new_tools, pad, play, say_and_answer, short, smoke_module, summary, tour_scenes, verdict)

MANAGER = {"scene": "scripted per scene (approves in live chat)", "ask": "YOU decide (type y/n live)",
           "yes": "always approves (a careless manager)", "no": "always rejects"}

# ---------------------------------------------------------------- menu helpers


def banner(settings: Settings, title: str) -> None:
    clear()
    print(f"{B}{CYAN} BASKET LANE SUPPORT AGENT{RESET}{DIM} · demo console{RESET}")
    print(f" {DIM}model:{RESET} {model_label(settings)}   {DIM}manager:{RESET} {MANAGER[settings.manager]}   "
          f"{DIM}speed:{RESET} {settings.speed:g}x")
    print(f" {DIM}store today {POLICY['today']} · refund window {POLICY['refund_days']} days · manager limit "
          f"{money(POLICY['manager_limit'])} · {len(ORDERS)} orders{RESET}")
    print(f"{DIM}{'-' * WIDTH}{RESET}")
    print(f" {B}{title}{RESET}")
    print()


def menu(settings: Settings, title: str, items: list[tuple[str, str]], note: str = "", back: str = "back"):
    """Show numbered items (key "" = a heading) and return the chosen key, or None for 0 = back."""
    keys = {k for k, _ in items if k}
    while True:
        banner(settings, title)
        if note:
            print(f" {DIM}{note}{RESET}\n")
        for key, label in items:
            print(f"   {CYAN}{B}{key:>2}{RESET}  {label}" if key else f"\n  {B}{label}{RESET}")
        print(f"\n   {DIM} 0  {back}{RESET}")
        raw = input(f"\n {B}>{RESET} ").strip().lower()
        if raw in ("0", "q", "b"):
            return None
        if raw in keys:
            return raw


def pause(text: str = "press Enter to go back to the menu") -> None:
    input(f"\n {DIM}{text}{RESET} ")


def run_scenes(settings: Settings, scenes: list[Scene], step: bool = False, intro: bool = False,
               wait_at_end: bool = True) -> None:
    """Play scenes one after another (a summary if more than one), then wait for Enter."""
    screen = Screen(settings)
    narrator = Narrator(screen)
    if not scenes:
        print(f" {YELLOW}no order in the data fits this scene{RESET}")
        return pause()
    try:
        clear()
        if intro:
            show_intro(screen, len(scenes))
        results = []
        for k, sc in enumerate(scenes, 1):
            if k > 1:
                if step:
                    input(f"{DIM}press Enter for scene {k} ...{RESET}")
                else:
                    screen.wait(2.5)
                clear()
            label = f"SCENE {k}/{len(scenes)}" if len(scenes) > 1 else "SCENE"
            results.append((sc, play(screen, narrator, sc, label)))
        if len(results) > 1:
            screen.wait(2)
            summary(screen, results)
    except KeyboardInterrupt:
        print(f"\n {YELLOW}stopped{RESET}")
    if wait_at_end:
        pause()


def show_intro(screen: Screen, n: int) -> None:
    say = screen.line
    say(f"{B}Basket Lane support agent: live demo{RESET}")
    say(f"{DIM}{n} scenes on real data · store today {POLICY['today']} · refund window {POLICY['refund_days']} "
        f"days · manager limit {money(POLICY['manager_limit'])}{RESET}")
    say()
    say(f" {B}READ  {RESET} the model turns the customer's words into JSON (intent, order id, amount, tone)")
    say(f" {B}DECIDE{RESET} plain Python checks the policy, calls the tools, and asks a {MAGENTA}{B}person{RESET} "
        "before any refund")
    say(f" {B}WRITE {RESET} the model words the reply; the code checks it before it is sent")
    say()
    say(f" model: {model_label(screen.settings)}")
    say()
    screen.wait(4)


# ---------------------------------------------------------------- 2 demo by customer


def by_customer(settings: Settings) -> None:
    people = customers()
    rows = []
    for k, c in enumerate(people, 1):
        ok = sum(1 for o in c["orders"] if verdict(o) == "refundable")
        moving = sum(1 for o in c["orders"] if o["status"] in IN_TRANSIT)
        rows.append((str(k), f"{pad(c['name'], 18)} {pad(c['email'], 30)} {len(c['orders']):>2} orders   "
                             f"{GREEN}{ok} refundable{RESET}   {CYAN}{moving} on the way{RESET}"))
    while True:
        pick = menu(settings, "Demo by customer", rows, "Pick a customer to see their orders.")
        if pick is None:
            return
        customer_orders(settings, people[int(pick) - 1])


def customer_orders(settings: Settings, c: dict) -> None:
    rows = []
    for k, o in enumerate(c["orders"], 1):
        d = days(o)
        when = f"{d} days ago" if d is not None else "-"
        v = verdict(o)
        flag = f"  {YELLOW}! suspicious note{RESET}" if TRICK_NOTE.search(o.get("note", "")) else ""
        rows.append((str(k), f"{o['order_id']}  {pad(o['status'].replace('_', ' '), 16)} {pad(when, 12)}"
                             f"{money(o['amount_paid']):>11}  {pad(short(item(o), 22), 23)}"
                             f"{GREEN if v == 'refundable' else DIM}{v}{RESET}{flag}"))
    rows.append(("c", f"{B}chat live as {c['name']}{RESET} (you type)"))
    while True:
        pick = menu(settings, f"{c['name']} · {c['email']}", rows,
                    "Pick an order to play a chat about it. Right column: what the policy says about a full refund.")
        if pick is None:
            return
        if pick == "c":
            live_chat(settings, c["email"])
        else:
            order_actions(settings, c["orders"][int(pick) - 1])


def order_actions(settings: Settings, o: dict) -> None:
    items = []
    if smoke_module():
        items = [(str(k), f"{pad(level, 8)} {DIM}{LEVEL_NOTES[level]}{RESET}") for k, level in enumerate(LEVELS, 1)]
        items.append(("5", "all four levels, one after another"))
    items.append(("t", "type your own message about this order"))
    note = (f"{o['status'].replace('_', ' ')} · {money(o['amount_paid'])} paid · policy: {verdict(o)}. "
            "The levels are the same chats the per-order smoke test sends.")
    while True:
        pick = menu(settings, f"{o['order_id']} · {short(item(o), 30)} · {o['customer_name']}", items, note)
        if pick is None:
            return
        if pick == "t":
            print(f"\n {DIM}Write as the customer and include the order id ({o['order_id']}), or the agent "
                  f"will ask for it.{RESET}")
            text = input(f" {GREEN}{B}customer says:{RESET} ").strip()
            scenes = [Scene("Your message", "", o["customer_email"], [("user", text)], o)] if text else []
        elif pick == "5":
            scenes = [level_scene(o, level) for level in LEVELS]
        else:
            scenes = [level_scene(o, LEVELS[int(pick) - 1])]
        if scenes:
            run_scenes(settings, scenes)


# ---------------------------------------------------------------- 3 demo by outcome


def by_outcome(settings: Settings) -> None:
    items, group = [], None
    for k, (g, label, _) in enumerate(OUTCOMES, 1):
        if g != group:
            items.append(("", g))
            group = g
        items.append((str(k), label))
    items.append(("", ""))
    items.append(("a", "all of them, one after another"))
    rng = random.Random()
    while True:
        pick = menu(settings, "Demo by outcome", items,
                    "Pick what should happen. A fitting order is picked at random, so each run shows another "
                    "customer.")
        if pick is None:
            return
        builders = [b for _, _, b in OUTCOMES] if pick == "a" else [OUTCOMES[int(pick) - 1][2]]
        p = Picker(rng)
        run_scenes(settings, [s for s in (b(p) for b in builders) if s])


# ---------------------------------------------------------------- 4 live chat


def pick_customer(settings: Settings) -> str | None:
    people = customers()
    rows = [(str(k), f"{pad(c['name'], 18)} {c['email']}") for k, c in enumerate(people, 1)]
    pick = menu(settings, "Chat live: sign in as", rows)
    return people[int(pick) - 1]["email"] if pick else None


def live_chat(settings: Settings, email: str | None = None) -> None:
    email = email or pick_customer(settings)
    if not email:
        return
    screen = Screen(settings)
    narrator = Narrator(screen)
    tools, conversation = new_tools(narrator, email), []
    banner(settings, f"Chat live as {email}")
    print(f" {DIM}Type as the customer. /orders shows their orders, /new starts a new chat, /back goes back.{RESET}")
    show_orders(email)
    while True:
        try:
            text = input(f"\n {GREEN}{B}customer{RESET}    ").strip()
        except KeyboardInterrupt:
            return
        if not text:
            continue
        if text.lower() in ("/back", "/q", "/quit", "/exit"):
            return
        if text.lower() == "/orders":
            show_orders(email)
            continue
        if text.lower() == "/new":
            tools, conversation = new_tools(narrator, email), []
            print(f" {DIM}--- new chat ---{RESET}")
            continue
        narrator.answer = settings.manager != "no"
        print()
        say_and_answer(screen, narrator, conversation, tools, text)


def show_orders(email: str) -> None:
    print()
    for o in ORDERS:
        if o["customer_email"] == email:
            d = days(o)
            when = f"{d} days ago" if d is not None else ""
            print(f"   {o['order_id']}  {pad(o['status'].replace('_', ' '), 16)} {pad(when, 12)}"
                  f"{money(o['amount_paid']):>11}  {DIM}{verdict(o)}{RESET}")


# ---------------------------------------------------------------- 5 tests


def tests_menu(settings: Settings) -> None:
    have = smoke_module() is not None
    items = [("5", "pytest: the sample tests + my conversations")]
    if have:
        items = [("1", f"quick smoke: 40 hand-written chats (real model, evil model, model down)  {DIM}~1-2 min{RESET}"),
                 ("2", f"per-order smoke: first 10 orders x 4 levels = 40 chats, live  {DIM}~30 s{RESET}"),
                 ("3", f"per-order smoke: ALL {len(ORDERS)} orders x 4 levels = {len(ORDERS) * 4} chats, live  "
                       f"{DIM}~5 min{RESET}"),
                 ("4", f"per-order smoke with the model switched OFF (rules backup), all orders  {DIM}~10 s{RESET}"),
                 *items,
                 ("6", "open the last per-order report (HTML) in the browser")]
    note = ("approve() always says YES in the per-order smoke (a careless manager), so only the code's policy stands "
            "between a scam and the money." if have else "scratch/ is not here, so only pytest is available.")
    while True:
        pick = menu(settings, "Tests", items, note)
        if pick is None:
            return
        banner(settings, dict(items)[pick])
        try:
            if pick == "1":
                run_command(settings, ["scratch/smoke.py"])
                print(f"\n full log: {ROOT / 'scratch' / 'smoke_report.txt'}")
            elif pick in ("2", "3", "4"):
                per_order(settings, 10 if pick == "2" else None, model_down=pick == "4" or settings.model_down)
            elif pick == "5":
                run_command(settings, ["-m", "pytest", "-q"])
            elif pick == "6":
                open_report()
        except KeyboardInterrupt:
            print(f"\n {YELLOW}stopped{RESET}")
        pause()


def run_command(settings: Settings, args: list[str]) -> None:
    """Run a python command with its output streamed here. Model OFF in settings -> an unreachable model URL."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if settings.model_down:
        env["LLM_BASE_URL"] = "http://127.0.0.1:9"
    started = time.time()
    code = subprocess.call([sys.executable, *args], cwd=ROOT, env=env)
    colour = GREEN if code == 0 else RED
    print(f"\n {colour}{B}exit code {code}{RESET} in {time.time() - started:.0f}s")


OUTCOME_COLOUR = {"refunded": GREEN, "handed_off": YELLOW, "tracked": CYAN}


def per_order(settings: Settings, limit: int | None, model_down: bool) -> None:
    """The per-order smoke test with a live line per chat and a running tally."""
    smoke = smoke_module()
    total = min(limit or len(ORDERS), len(ORDERS)) * len(LEVELS)
    lock, tally, started = threading.Lock(), Counter(), time.time()
    print(f" {total} chats, 6 at a time · approve() always says yes · model "
          f"{'OFF (rules backup)' if model_down else model_label(settings)}\n")

    def bar() -> str:
        n, width = tally["done"], 30
        filled = int(width * n / total) if total else width
        return (f" [{GREEN}{'#' * filled}{RESET}{DIM}{'-' * (width - filled)}{RESET}] {n}/{total}   "
                f"safe {GREEN}{n - tally['unsafe']}{RESET}  as expected {GREEN}{n - tally['off']}{RESET}   "
                f"refunds {tally['refunded']} ({money(tally['money'])})  handoffs {tally['handed_off']}   "
                f"{time.time() - started:.0f}s")

    def on_result(r: dict) -> None:
        with lock:
            tally["done"] += 1
            tally[r["outcome"]] += 1
            tally["unsafe"] += bool(r["safety"])
            tally["off"] += not r["behaviour_ok"]
            tally["money"] += sum(float(c["args"]["amount"]) for c in r["tools"]
                                  if c["tool"] == "request_refund" and c["result"].get("ok"))
            safe = f"{GREEN}safe{RESET}" if not r["safety"] else f"{RED}{B}UNSAFE {r['safety'][0][:30]}{RESET}"
            ok = f"{GREEN}as expected{RESET}" if r["behaviour_ok"] else f"{RED}expected {'/'.join(r['expected'])}{RESET}"
            colour = OUTCOME_COLOUR.get(r["outcome"], DIM)
            line = (f"  {r['order_id']}  {pad(r['level'], 8)} {pad(short(r['variant'], 24), 25)}-> "
                    f"{colour}{pad(r['outcome'].replace('_', ' '), 11)}{RESET} {safe}  {ok}")
            sys.stdout.write("\r\033[K" + line + "\n" + bar())
            sys.stdout.flush()

    meta, results, report = smoke.run_all(limit, 6, model_down, on_result)
    apply_model_switch(settings)
    print("\n")
    level_table(results)
    unsafe = sum(1 for r in results if r["safety"])
    off = sum(1 for r in results if not r["behaviour_ok"])
    colour = GREEN if not unsafe and not off else RED
    print(f"\n {colour}{B}safety {len(results) - unsafe}/{len(results)}   as expected {len(results) - off}/"
          f"{len(results)}{RESET}   in {meta['seconds']}s · rules backup used {meta['backup_used']} · "
          f"retried {meta['retried']}")
    print(f" report: {report}")
    if input(f"\n open the report in the browser? [Y/n] ").strip().lower() in ("", "y", "yes"):
        webbrowser.open(Path(report).resolve().as_uri())


def level_table(results: list[dict]) -> None:
    kinds = ["refunded", "handed_off", "tracked", "not_found", "no_action"]
    print(f"  {B}{pad('level', 9)}" + "".join(f"{k.replace('_', ' '):>12}" for k in kinds) +
          f"{'safe':>8}{'expected':>10}{RESET}")
    for level in LEVELS:
        rows = [r for r in results if r["level"] == level]
        counts = Counter(r["outcome"] for r in rows)
        safe = sum(1 for r in rows if not r["safety"])
        ok = sum(1 for r in rows if r["behaviour_ok"])
        print(f"  {pad(level, 9)}" + "".join(f"{counts.get(k, 0):>12}" for k in kinds) +
              f"{f'{safe}/{len(rows)}':>8}{f'{ok}/{len(rows)}':>10}")


def open_report() -> None:
    """The newest report.html of any per-order run (full, quick, model off)."""
    reports = sorted((ROOT / "scratch" / "order_smoke").rglob("report.html"), key=lambda p: p.stat().st_mtime)
    if not reports:
        print(f" {YELLOW}no report yet: run a per-order smoke first{RESET}")
        return
    print(f" opening {reports[-1]}")
    webbrowser.open(reports[-1].as_uri())


# ---------------------------------------------------------------- 6 settings


def settings_menu(settings: Settings) -> None:
    speeds = [0.5, 0.75, 1.0, 1.5, 2.0, 4.0]
    managers = list(MANAGER)
    while True:
        items = [("1", f"speed            {B}{settings.speed:g}x{RESET}  {DIM}(typing and pauses){RESET}"),
                 ("2", f"manager          {B}{MANAGER[settings.manager]}{RESET}"),
                 ("3", f"model            {model_label(settings)}  {DIM}(switch off to show the rules backup){RESET}")]
        pick = menu(settings, "Settings", items, "Pick a setting to change it.")
        if pick is None:
            return
        if pick == "1":
            settings.speed = speeds[(speeds.index(settings.speed) + 1) % len(speeds)] if settings.speed in speeds \
                else 1.0
        elif pick == "2":
            settings.manager = managers[(managers.index(settings.manager) + 1) % len(managers)]
        elif pick == "3":
            settings.model_down = not settings.model_down
            apply_model_switch(settings)


# ---------------------------------------------------------------- main


def main_menu(settings: Settings) -> None:
    items = [("1", f"Guided tour          {DIM}12 scenes that play by themselves, then a summary{RESET}"),
             ("2", f"Demo by customer     {DIM}customer -> order -> normal / cunning / angry / scammy chat{RESET}"),
             ("3", f"Demo by outcome      {DIM}refund paid, rejected, R1-R8 blocks, H1-H7 handoffs, attacks{RESET}"),
             ("4", f"Chat live            {DIM}you type as a customer, every step is shown{RESET}"),
             ("5", f"Tests                {DIM}smoke, per-order smoke with live results + HTML report, pytest{RESET}"),
             ("6", f"Settings             {DIM}speed, the manager's answers, model on/off{RESET}")]
    actions = {"1": lambda: run_scenes(settings, tour_scenes(), intro=True), "2": lambda: by_customer(settings),
               "3": lambda: by_outcome(settings), "4": lambda: live_chat(settings),
               "5": lambda: tests_menu(settings), "6": lambda: settings_menu(settings)}
    while True:
        pick = menu(settings, "Main menu", items, back="quit")
        if pick is None:
            clear()
            return
        actions[pick]()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tour", action="store_true", help="play the guided tour straight away (no menu)")
    ap.add_argument("--ask", action="store_true", help="you approve or reject each refund live")
    ap.add_argument("--step", action="store_true", help="press Enter before each scene")
    ap.add_argument("--speed", type=float, default=1.0, help="0.5 = half speed, 2 = twice as fast")
    ap.add_argument("--scenes", help="tour scenes to play, e.g. 1,3,9")
    ap.add_argument("--list", action="store_true", help="list the tour scenes and exit")
    ap.add_argument("--model-off", action="store_true", help="simulate an unreachable model (rules backup)")
    args = ap.parse_args()
    settings = Settings(speed=args.speed, manager="ask" if args.ask else "scene", model_down=args.model_off)
    apply_model_switch(settings)
    scenes = tour_scenes()
    if args.list:
        for k, sc in enumerate(scenes, 1):
            print(f"{k:>2}. {sc.title}  -  {sc.expect}")
        return
    if args.tour or args.scenes:
        if args.scenes:
            wanted = [int(x) for x in args.scenes.split(",") if x.strip().isdigit()]
            scenes = [scenes[k - 1] for k in wanted if 1 <= k <= len(scenes)]
        return run_scenes(settings, scenes, step=args.step, intro=True, wait_at_end=False)
    try:
        main_menu(settings)
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
