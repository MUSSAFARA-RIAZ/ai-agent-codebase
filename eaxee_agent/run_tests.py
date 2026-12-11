"""Runs the test questions against the live EAXEE test data and checks each answer.

Each question runs in a fresh conversation. An answer passes when it contains every expected name.
The run prints one line per question and saves the full answers to test_results/ for comparing runs.

    .\\.venv\\Scripts\\python.exe run_tests.py               # all questions once
    .\\.venv\\Scripts\\python.exe run_tests.py --repeat 3    # each question 3 times, to see flaky ones
    .\\.venv\\Scripts\\python.exe run_tests.py --only 3 6    # just questions 3 and 6
"""
import argparse
import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path

from agents import Runner, ToolCallItem
from agents.items import ToolCallOutputItem

from main import MAX_TURNS, RUN_CONFIG, build_agent

# Expected answers for the TOGAF hotel in architecture1 (see docs/test-questions.md).
# Every entry in "expect" must appear in the answer; a list means any one of its spellings.
TESTS = [
    {"question": "If Guest Database Cluster goes down, which business services are affected?",
     "expect": ["Online Booking", "Express Check-in"]},
    {"question": "Which teams are affected if Hotel PMS stops working?",
     "expect": ["IT Operations", "Front Office", "Guest Services", "Finance"]},
    {"question": "What has to happen before Settle bill?",
     "expect": ["Check in guest", "Make reservation", "Verify identity"]},
    {"question": "What will be affected when Legacy Web Runtime goes out of support?",
     "expect": ["Legacy Guest Portal", "Express Check-in"]},
    {"question": "Why are we launching express check-in?",
     "expect": ["under 2 minutes", "mobile check-in"]},
    {"question": "Which applications are over budget?",
     "expect": ["Booking Engine", "Identity Verification", "Legacy Guest Portal"]},
    {"question": "Which applications have low or very low availability?",
     "expect": ["Legacy Guest Portal"]},
    {"question": "What needs attention?",
     "expect": ["Express Check-in", "Legacy Guest Portal", "Legacy Web Runtime", "Payment Card Token"]},
    {"question": "Which applications go out of production before 2028?",
     "expect": ["Legacy Guest Portal", ["2027-06-30", "30 June 2027", "June 30, 2027", "30 Jun 2027"]]},
    {"question": "What is the total allocated budget for our business services?",
     "expect": [["850,000", "850000", "850 000"]]},
]

CONCURRENT_RUNS = 5
RESULTS_DIR = Path(__file__).with_name("test_results")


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
        for record in output.get("items", []):
            names[record.get("id")] = record.get("name")
            for link in record.get("connections") or []:
                if link.get("object"):
                    names[link["object"].get("id")] = link["object"].get("name")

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
    text = normalize(answer)
    reached, skipped = [], {}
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
        return f"filter {names.get(arguments.get('concept_id'), arguments.get('concept_id'))} where {conditions}"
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


async def run_one(agent, number: int, test: dict, limit: asyncio.Semaphore) -> dict:
    async with limit:
        started = time.monotonic()
        try:
            result = await Runner.run(agent, test["question"], max_turns=MAX_TURNS, run_config=RUN_CONFIG)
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

    agent = build_agent()
    chosen = [(n, t) for n, t in enumerate(TESTS, 1) if not args.only or n in args.only]
    limit = asyncio.Semaphore(CONCURRENT_RUNS)
    results = await asyncio.gather(*(run_one(agent, n, t, limit) for n, t in chosen for _ in range(args.repeat)))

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
