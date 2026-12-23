"""Runs the test questions against the live EAXEE test data and checks each answer.

Each question runs in a fresh conversation. An answer passes when it contains every expected name.
The run prints one line per question and saves the full answers to evals/results/ for comparing runs.
Every question is a paid model run. From the repository root:

    python -m evals.run_tests               # all questions once
    python -m evals.run_tests --repeat 3    # each question 3 times, to see flaky ones
    python -m evals.run_tests --only 3 6    # just questions 3 and 6
"""
import argparse
import asyncio
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

from agents import Runner, ToolCallItem
from agents.items import ToolCallOutputItem

from eaxee_agent.agent import MAX_TURNS, RUN_CONFIG, build_agent, local_access

# Expected answers for the TOGAF hotel in architecture1 (see docs/test-questions.md).
# Every entry in "expect" must appear in the answer; a list means any one of its spellings.
TESTS = [
    # Dependency chains
    {"question": "If Guest Database Cluster goes down, which business services are affected?",
     "expect": ["Online Booking", "Express Check-in", "Room Readiness"]},
    {"question": "Which teams are affected if Hotel PMS stops working?",
     "expect": ["IT Operations", "Front Office", "Guest Services", "Finance"]},
    {"question": "What has to happen before Settle bill?",
     "expect": ["Check out guest", "Deliver stay services", "Check in guest", "Verify identity", "Prepare room",
                "Send pre-arrival message", "Make reservation", "Search rooms"]},
    {"question": "What will be affected when Legacy Web Runtime goes out of support?",
     "expect": ["Legacy Guest Portal", "Express Check-in"]},
    {"question": "Why are we launching express check-in?",
     "expect": ["under 2 minutes", "mobile check-in"]},
    # Attribute questions
    {"question": "Which applications are over budget?",
     "expect": ["Booking Engine", "Identity Verification", "Legacy Guest Portal", "Housekeeping App",
                "Revenue Management System", "SMS Gateway"]},
    {"question": "Which applications have low or very low availability?",
     "expect": ["Legacy Guest Portal", "Spa Booking"]},
    {"question": "What needs attention?",
     "expect": ["Express Check-in", "Legacy Guest Portal", "Legacy Web Runtime", "Payment Card Token", "Spa Booking",
                "Legacy portal decommission"]},
    {"question": "Which applications go out of production before 2028?",
     "expect": ["Legacy Guest Portal", ["2027-06-30", "30 June 2027", "June 30, 2027", "30 Jun 2027"]]},
    {"question": "What is the total allocated budget for our business services?",
     "expect": [["1,160,000", "1160000", "1 160 000", "1.16 million"]]},
    # Long chains (5 to 6 hops) and hubs
    {"question": "If the Riyadh Data Center goes offline, which business services are affected?",
     "expect": ["Online Booking", "Express Check-in", "Room Readiness"]},
    {"question": "If the cloud region goes down, which business services are affected?",
     "expect": ["Online Booking", "Express Check-in", "Payment Service", "Loyalty Rewards", "Dining Service",
                "Guest Communications"]},
    {"question": "Where is guest profile data physically stored?",
     # Vague: the physical data component is a fair answer; servers and data centres are a follow-up.
     "expect": [["PMS Database Schema", "RUH-DB-01", "Riyadh Data Center"]]},
    {"question": "Which applications use guest profile data?",
     "expect": ["Hotel PMS", "Identity Verification", "Legacy Guest Portal", "Loyalty Platform", "CRM",
                "Marketing Automation", "Guest Mobile App", "Data Warehouse", "Spa Booking", "Digital Key Service",
                "Wi-Fi Portal", "Email Service", "SMS Gateway", "Point of Sale"]},
    {"question": "What are the steps of the guest journey, in order, from searching for a room to the end?",
     "expect": ["Search rooms", "Make reservation", "Send pre-arrival message", "Verify identity", "Check in guest",
                "Deliver stay services", "Check out guest", "Settle bill", "Send post-stay survey"]},
    {"question": "How do we measure progress on the check-in goal?",
     "expect": ["Average check-in time"]},
    {"question": "Which teams depend on the Identity Provider?",
     "expect": ["Guest Services", "Finance", "Revenue Management Office", "Food and Beverage", "IT Operations"]},
    # Metamodel: forms, limits, appearance
    {"question": "On which page of the Logical Application Component form can I find Production End Date?",
     "expect": ["Characteristics", "Lifecycle"]},
    {"question": "Which page of the Process form shows the roles it involves?",
     "expect": ["Organization"]},
    {"question": "How many data entities can one logical application component operate on?",
     "expect": [["no limit", "unlimited", "any number", "no maximum", "no upper limit", "as many"]]},
    {"question": "What colour and icon does Logical Application Component use?",
     "expect": ["#87cefa", "application-component"]},
    {"question": "What types of attributes does EAXEE have, and how can attributes be grouped on a form?",
     "expect": ["primary", "relationship", "tabular"]},
    # Overview
    {"question": "What is the data in this repository about?",
     "expect": ["hotel"]},
    {"question": "Do the objects together make up any use case? If yes, briefly explain it.",
     "expect": [["hotel", "guest"], ["check-in", "check in"]]},
]

CONCURRENT_RUNS = 5
RESULTS_DIR = Path(__file__).with_name("results")


def normalize(text: str) -> str:
    """Lower case, and plain hyphens for the non-breaking ones models like to use."""
    return re.sub(r"[‐-―]", "-", text).lower()


def missing_names(answer: str, expect: list) -> list[str]:
    text = normalize(answer)
    return [spellings if isinstance(spellings, str) else spellings[0]
            for spellings in expect
            if not any(normalize(s) in text for s in ([spellings] if isinstance(spellings, str) else spellings))]


def summarize_path(items: list, answer: str) -> dict:
    """How the agent got to its answer: where it started, the steps it took, and the links it was
    shown but did not take. A link counts as taken when a later call asks for that object."""
    outputs = {item.call_id: item.output for item in items if isinstance(item, ToolCallOutputItem)}
    calls = []
    for item in items:
        if isinstance(item, ToolCallItem):
            try:
                arguments = json.loads(getattr(item.raw_item, "arguments", "") or "{}")
            except ValueError:
                arguments = {}
            output = outputs.get(getattr(item.raw_item, "call_id", None))
            calls.append((item.tool_name, arguments, output if isinstance(output, dict) else {}))

    # Names for every id seen, so steps read as names.
    names = {}
    for _, _, output in calls:
        query_records = [r for result in output.get("results", []) for r in result.get("items", [])]
        for record in output.get("items", []) + output.get("start", []) + query_records:
            names[record.get("id")] = record.get("name")
            for link in record.get("connections") or []:
                if link.get("object"):
                    names[link["object"].get("id")] = link["object"].get("name")
            for path in record.get("paths") or []:  # traverse results
                names.update({hop.get("id"): hop.get("name") for hop in path})

    steps, offered = [], []  # offered: (step number, label, object id) for every object link returned
    for number, (tool, arguments, output) in enumerate(calls):
        steps.append(step_label(tool, arguments, output, names))
        for record in output.get("items", []):
            for link in record.get("connections") or []:
                if link.get("object"):
                    offered.append((number, link.get("label"), link["object"].get("id")))

    asked_later = lambda number: {i for _, arguments, _ in calls[number + 1:] for i in (arguments.get("ids") or [])}
    visited = {names.get(i, i) for _, arguments, _ in calls for i in (arguments.get("ids") or [])}
    visited |= {arguments["name"] for tool, arguments, _ in calls if tool == "list_objects" and arguments.get("name")}
    # Every object on a traverse path was explored, even though the agent never looked it up by itself.
    visited |= {hop.get("name") for tool, _, output in calls if tool == "traverse_objects"
                for record in output.get("items", []) for path in record.get("paths") or [] for hop in path}
    text = normalize(answer)
    reached, skipped = [], {}
    for tool, _, output in calls:  # a traverse ends where it ends: its results named in the answer
        if tool == "traverse_objects":
            reached += [r.get("name") for r in output.get("items", [])
                        if normalize(str(r.get("name"))) in text and r.get("name") not in reached]
    for number, label, object_id in offered:
        name = names.get(object_id, object_id)
        if object_id in asked_later(number) or name in visited:
            continue
        if normalize(name) in text:  # shown in the last step and named in the answer: where it ended
            if name not in reached:
                reached.append(name)
        else:
            skipped.setdefault(label, [])
            if name not in skipped[label]:
                skipped[label].append(name)
    return {"start": steps[0] if steps else "", "path": steps + (["answer: " + ", ".join(reached)] if reached else []),
            "not_explored": skipped}


def step_label(tool: str, arguments: dict, output: dict, names: dict) -> str:
    """One step of the path in words, e.g. "Hotel PMS, Booking Engine" or "all Business Service"."""
    if "error" in output:
        return f"{tool} failed: {output['error'][:80]}"
    if tool == "list_objects":
        if arguments.get("ids"):
            return ", ".join(names.get(i, i) for i in arguments["ids"])
        if arguments.get("name"):
            return arguments["name"]
        concepts = sorted({r.get("concept") for r in output.get("items", []) if r.get("concept")})
        return "all " + (", ".join(concepts) if arguments.get("concept_id") else (arguments.get("kind") or "objects"))
    if tool == "query_objects":
        conditions = "; ".join(f"{f.get('attribute')} {f.get('operator')} {f.get('value')}" for f in arguments.get("filters", []))
        concepts = ", ".join(r.get("concept") or r.get("conceptId") for r in output.get("results", []))
        return f"filter {concepts or arguments.get('concept_ids')} where {conditions}"
    if tool == "traverse_objects":
        start = ", ".join(names.get(i, i) for i in arguments.get("start_ids") or [])
        hops = " > ".join(f"{step.get('concept')}{' (repeat)' if step.get('repeat') else ''}"
                          for step in output.get("steps", []))
        stopped = output.get("stoppedAt")
        return f"traverse {start} > {hops} ({output.get('total', 0)} found"                + (f", stopped at step {stopped['step']})" if stopped else ")")
    if tool == "list_concepts":
        return "metamodel lookup: " + (arguments.get("name") or ", ".join(arguments.get("ids") or []) or "all")
    return tool.replace("_", " ")


def trace_text(result: dict) -> str:
    """A few readable lines per question."""
    lines = [f"Q{result['number']}  {'PASS' if result['passed'] else 'FAIL'}  {result['question']}"]
    if result.get("error"):
        return "\n".join(lines + [f"  error: {result['error']}", ""])
    lines.append(f"  {result['seconds']}s, {result['input_tokens'] + result['output_tokens']:,} tokens,"
                 f" {len(result['tool_calls'])} tool calls")
    if result["missing"]:
        lines.append(f"  missing from answer: {', '.join(result['missing'])}")
    lines.append(f"  start: {result['start']}")
    lines.append(f"  path:  {'  ->  '.join(result['path'])}")
    if result["not_explored"]:
        lines.append("  not explored:")
        lines += [f"    {label}: {', '.join(found)}" for label, found in result["not_explored"].items()]
    return "\n".join(lines + [""])


async def run_one(agent, access, number: int, test: dict, limit: asyncio.Semaphore) -> dict:
    async with limit:
        started = time.monotonic()
        try:
            result = await Runner.run(agent, test["question"], context=access, max_turns=MAX_TURNS,
                                      run_config=RUN_CONFIG)
        except Exception as error:  # a failed run is a failed test, not a crashed test run
            return {"number": number, "question": test["question"], "passed": False,
                    "missing": [], "error": f"{type(error).__name__}: {error}"}
        usage = result.context_wrapper.usage
        answer = str(result.final_output)
        missing = missing_names(answer, test["expect"])
        return {
            "number": number,
            "question": test["question"],
            "passed": not missing,
            "missing": missing,
            "seconds": round(time.monotonic() - started, 1),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model_calls": usage.requests,
            **summarize_path(result.new_items, answer),
            "tool_calls": [f"{item.tool_name} {getattr(item.raw_item, 'arguments', '')}"
                           for item in result.new_items if isinstance(item, ToolCallItem)],
            "answer": answer,
        }


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run the EAXEE agent test questions.")
    parser.add_argument("--only", type=int, nargs="+", metavar="N", help="question numbers to run")
    parser.add_argument("--repeat", type=int, default=1, metavar="N", help="runs per question")
    args = parser.parse_args()

    logging.basicConfig(format="%(message)s")
    logging.getLogger("eaxee_agent").setLevel(logging.INFO)
    access = local_access()
    agent = await build_agent(access)
    chosen = [(n, t) for n, t in enumerate(TESTS, 1) if not args.only or n in args.only]
    limit = asyncio.Semaphore(CONCURRENT_RUNS)
    results = await asyncio.gather(*(run_one(agent, access, n, t, limit) for n, t in chosen for _ in range(args.repeat)))

    print(f"\n{'#':>2}  {'result':6}  {'tools':>5}  {'tokens':>7}  {'secs':>5}  question / missing")
    for r in sorted(results, key=lambda r: r["number"]):
        if "error" in r:
            print(f"{r['number']:>2}  ERROR   {r['question']}\n{'':>33}{r['error']}")
            continue
        print(f"{r['number']:>2}  {'pass' if r['passed'] else 'FAIL':6}  {len(r['tool_calls']):>5}  "
              f"{r['input_tokens'] + r['output_tokens']:>7}  {r['seconds']:>5}  {r['question']}")
        if r["missing"]:
            print(f"{'':>33}missing: {', '.join(r['missing'])}")

    done = [r for r in results if "error" not in r]
    print(f"\nPassed {sum(r['passed'] for r in results)} of {len(results)}."
          f" Tool calls {sum(len(r['tool_calls']) for r in done)},"
          f" tokens {sum(r['input_tokens'] + r['output_tokens'] for r in done)}.")

    RESULTS_DIR.mkdir(exist_ok=True)
    saved = RESULTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M%S}"
    results.sort(key=lambda r: r["number"])
    saved.with_suffix(".json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    saved.with_suffix(".txt").write_text("\n".join(trace_text(r) for r in results), encoding="utf-8")
    print(f"Paths saved to {saved}.txt, full answers to {saved}.json")


if __name__ == "__main__":
    asyncio.run(main())
