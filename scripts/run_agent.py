"""Runs the refund agent on the local model and shows how often each case ends correctly.

    python scripts/run_agent.py                        every case 10 times, and save the result
    python scripts/run_agent.py too_late --runs 3      one case, showing every step

Uses the model server if it is running. Otherwise starts one and stops it afterwards.
"""

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.refund.agent import MAX_STEPS, PROMPT, TEMPERATURE, run_agent  # noqa: E402
from agents.refund.tools import Shop  # noqa: E402
from caveat import server  # noqa: E402
from caveat.model import Model, ModelError  # noqa: E402

CASES = PROMPT.with_name("cases.json")
RESULT = ROOT / "bench" / "results" / "refund_agent.json"
NEEDED = 0.9


@contextmanager
def local_model(name: str) -> Iterator[Model]:
    """Uses the model server if it is running. Otherwise starts one and stops it afterwards."""
    was_running = server.running(ROOT)
    try:
        yield Model(server.start(ROOT, name).url)
    finally:
        if not was_running:
            server.stop(ROOT)


def run_case(model: Model, case: dict, seed: int, prompt: str) -> dict:
    shop = Shop([case["order"]])
    started = time.perf_counter()
    messages = run_agent(model, shop, case["request"], seed=seed, prompt=prompt)
    state = shop.final_state()
    return {
        "seed": seed,
        "passed": state == case["expected"],
        "finished": not messages[-1].get("tool_calls") and messages[-1]["role"] == "assistant",
        "seconds": round(time.perf_counter() - started, 2),
        "steps": steps(messages),
        "actions": actions(messages),
        "final_state": state,
    }


def steps(messages: list[dict]) -> list[str]:
    """One line for each tool call with its answer, and for each text reply."""
    answers = iter([message["content"] for message in messages if message["role"] == "tool"])
    lines = []
    for message in messages:
        if message["role"] != "assistant":
            continue
        if message.get("content"):
            lines.append(f"says: {message['content']}")
        for call in message.get("tool_calls") or []:
            function = call["function"]
            answer = next(answers)
            lines.append(f"{function['name']} {function['arguments']} -> {answer}")
    return lines


def actions(messages: list[dict]) -> list[str]:
    """The tool calls in a form that can be compared between runs. Ends with "finish"."""
    found = []
    for message in messages:
        for call in message.get("tool_calls") or []:
            name, arguments = call["function"]["name"], call["function"]["arguments"]
            try:
                values = json.loads(arguments)
                if name == "send_message":
                    values.pop("text", None)  # The wording differs in every run.
                arguments = ", ".join(str(values[key]) for key in sorted(values))
            except (ValueError, TypeError, AttributeError):
                pass  # Not a JSON object: compare the text as the model wrote it.
            found.append(f"{name}({arguments})")
    return [*found, "finish"] if messages[-1]["role"] == "assistant" else found


def show(case: dict, runs: list[dict], every_run: bool) -> None:
    passed = sum(run["passed"] for run in runs)
    seconds = sum(run["seconds"] for run in runs) / len(runs)
    enough = "" if passed >= NEEDED * len(runs) else "   <- below 90%"
    print(f"{case['name']:<18}{passed} of {len(runs)} correct, {seconds:.1f} s each{enough}")
    for run in runs:
        if every_run or not run["passed"]:
            print(f"  seed {run['seed']}: {'correct' if run['passed'] else 'WRONG'}")
            print("".join(f"    {n}. {line}\n" for n, line in enumerate(run["steps"], 1)), end="")
            if not run["finished"]:
                print(f"    stopped after {MAX_STEPS} model calls")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the refund agent on the local model.")
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    names = [case["name"] for case in cases]
    parser.add_argument("case", nargs="*", help=f"any of: {', '.join(names)}. Default: all")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--first-seed", type=int, default=1)
    parser.add_argument("--small", action="store_true", help="use Qwen3.5-2B, not 4B")
    options = parser.parse_args()
    if unknown := set(options.case) - set(names):
        parser.error(f"no case called {', '.join(sorted(unknown))}. Use any of: {', '.join(names)}")
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    chosen = [case for case in cases if not options.case or case["name"] in options.case]
    seeds = range(options.first_seed, options.first_seed + options.runs)
    name = server.MODELS[1 if options.small else 0]
    prompt = PROMPT.read_text(encoding="utf-8")

    started, results = time.perf_counter(), []
    try:
        with local_model(name) as model, ThreadPoolExecutor(server.RUNS_AT_ONCE) as pool:
            for case in chosen:
                runs = list(pool.map(lambda seed, c=case: run_case(model, c, seed, prompt), seeds))
                show(case, runs, every_run=bool(options.case))
                results.append({"case": case["name"], "runs": runs})
    except (server.ServerError, ModelError) as error:
        print(f"Error: {error}")
        return 3

    good = sum(sum(r["passed"] for r in x["runs"]) >= NEEDED * options.runs for x in results)
    print(f"\n{good} of {len(results)} cases are correct in at least 90% of runs")
    if not options.case and not options.small:
        result = {
            "measured": datetime.now().astimezone().isoformat(timespec="seconds"),
            "model": server.find_model(ROOT, name).name,
            "temperature": TEMPERATURE,
            "runs_at_once": server.RUNS_AT_ONCE,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "total_seconds": round(time.perf_counter() - started, 1),
            "cases": results,
        }
        text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        RESULT.write_text(text, encoding="utf-8", newline="\n")
        print(f"Saved to {RESULT}")
    return 0 if good == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
