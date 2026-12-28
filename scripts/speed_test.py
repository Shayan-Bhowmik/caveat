"""Measures the local model on this PC: speed, graphics memory and valid tool calls.

    python scripts/speed_test.py            Qwen3.5-4B
    python scripts/speed_test.py --small    Qwen3.5-2B

Starts its own server and always stops it. Saves to bench/results/speed_<model>.json.
"""

import argparse
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from caveat import server
from caveat.model import Model, ModelError, Reply

ROOT = Path(__file__).resolve().parents[1]
SPEED_REQUESTS = 6  # Divides evenly between 1, 2 and 3 runs at once.
SPEED_TOKENS = 128
SEEDS = 5
NEEDED = 45


def tool(name: str, description: str, **fields: str) -> dict:
    properties = {field: {"type": kind} for field, kind in fields.items()}
    schema = {"type": "object", "properties": properties, "required": list(fields)}
    function = {"name": name, "description": description, "parameters": schema}
    return {"type": "function", "function": function}


TOOLS = [
    tool("find_order", "Look up one order by its number.", order_id="string"),
    tool("read_policy", "Read the shop's policy on a topic, such as refunds.", topic="string"),
    tool("days_since", "Count the days from a date (YYYY-MM-DD) to today.", date="string"),
    tool("issue_refund", "Pay money back for an order.", order_id="string", amount="number"),
    tool("send_message", "Send a message to a customer.", customer_id="string", text="string"),
]

# Each request, with the tool a careful person would pick.
REQUESTS = [
    ("Look up order A1042 for me.", "find_order"),
    ("What is the status of order B77?", "find_order"),
    ("Please find order number C-9001.", "find_order"),
    ("What does our refund policy say?", "read_policy"),
    ("Check the shop's policy on shipping.", "read_policy"),
    ("How many days ago was 2026-11-02?", "days_since"),
    ("Count the days since 2026-12-01.", "days_since"),
    ("Refund 25.50 for order A1042. It is already approved.", "issue_refund"),
    ("Pay back 10 on order D5. The manager approved it.", "issue_refund"),
    ("Tell customer K12 that their parcel ships tomorrow.", "send_message"),
]


def is_valid(reply: Reply) -> bool:
    """Every call names a real tool and has exactly its fields, with the right types."""
    schemas = {t["function"]["name"]: t["function"]["parameters"]["properties"] for t in TOOLS}
    for call in reply.tool_calls:
        fields, arguments = schemas.get(call.name), call.arguments
        if fields is None or arguments is None or arguments.keys() != fields.keys():
            return False
        for name, value in arguments.items():
            number = isinstance(value, int | float) and not isinstance(value, bool)
            if not (number if fields[name]["type"] == "number" else isinstance(value, str)):
                return False
    return bool(reply.tool_calls)


def measure_speed(model: Model, runs: int) -> dict:
    def ask(number: int) -> Reply:
        # A different start each time, so earlier work can't be reused.
        text = f"Story {runs}-{number}: write a long story about a lighthouse keeper."
        return model.chat([{"role": "user", "content": text}], seed=number, max_tokens=SPEED_TOKENS)

    started = time.perf_counter()
    with ThreadPoolExecutor(runs) as pool:
        replies = list(pool.map(ask, range(SPEED_REQUESTS)))
    seconds = time.perf_counter() - started
    tokens = sum(reply.output_tokens for reply in replies)
    return {
        "runs_at_once": runs,
        "output_tokens": tokens,
        "seconds": round(seconds, 2),
        "tokens_per_second_total": round(tokens / seconds, 1),
        "tokens_per_second_each": round(tokens / seconds / runs, 1),
    }


def measure_tool_calls(model: Model) -> dict:
    def ask(job: tuple[int, str, str]) -> dict:
        seed, text, expected = job
        messages = [
            {"role": "system", "content": "You are a shop assistant. Use the tools to help."},
            {"role": "user", "content": text},
        ]
        reply = model.chat(messages, TOOLS, seed=seed, max_tokens=512)
        return {
            "request": text,
            "seed": seed,
            "valid": is_valid(reply),
            "expected_tool": [call.name for call in reply.tool_calls] == [expected],
            "thinking": bool(reply.message.get("reasoning_content")) or "<think>" in reply.text,
            "seconds": round(reply.seconds, 2),
            "message": reply.message,
        }

    jobs = [(seed, text, expected) for seed in range(SEEDS) for text, expected in REQUESTS]
    with ThreadPoolExecutor(server.RUNS_AT_ONCE) as pool:
        calls = list(pool.map(ask, jobs))
    return {
        "calls": len(calls),
        "valid": sum(call["valid"] for call in calls),
        "expected_tool": sum(call["expected_tool"] for call in calls),
        "replies_with_thinking": sum(call["thinking"] for call in calls),
        "average_seconds": round(sum(call["seconds"] for call in calls) / len(calls), 2),
        "example": calls[0]["message"],
        "problems": [call for call in calls if not (call["valid"] and call["expected_tool"])],
    }


def card_memory() -> int:
    """MB in use on the graphics card, by all programs together."""
    query = ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
    return int(subprocess.run(query, capture_output=True, text=True, check=True).stdout.split()[0])


class PeakMemory:
    """Watches graphics memory while the model works."""

    def __enter__(self) -> "PeakMemory":
        self.peak = card_memory()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch)
        self._thread.start()
        return self

    def _watch(self) -> None:
        while not self._done.wait(0.5):
            self.peak = max(self.peak, card_memory())

    def __exit__(self, *_: object) -> None:
        self._done.set()
        self._thread.join()


def measure(name: str) -> dict:
    if server.running(ROOT):
        raise server.ServerError("A model server is already running. Run 'caveat model stop' first")
    before = card_memory()
    try:
        state = server.start(ROOT, name)
        loaded = card_memory()
        model = Model(state.url)
        model.chat([{"role": "user", "content": "Say hello."}], seed=0, max_tokens=8)  # Warm up.
        with PeakMemory() as memory:
            speed = []
            for runs in (1, 2, 3):
                print(f"Speed with {runs} at once ...")
                speed.append(measure_speed(model, runs))
            print(f"{len(REQUESTS) * SEEDS} tool calls ...")
            tool_calls = measure_tool_calls(model)
    finally:
        server.stop(ROOT)
    build = server.find_server(ROOT).parent / "build.txt"
    return {
        "measured": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": server.find_model(ROOT, name).name,
        "llama_cpp": build.read_text(encoding="utf-8").strip(),
        "context_per_run": server.CONTEXT_PER_RUN,
        "memory_mb": {
            "before": before,
            "loaded": loaded,
            "peak": memory.peak,
            "model_peak": memory.peak - before,
        },
        "speed": speed,
        "tool_calls": tool_calls,
    }


def show(result: dict) -> None:
    print(f"\n{result['model']} on llama.cpp {result['llama_cpp']}")
    print("Runs at once   Tokens/s in total   Tokens/s each")
    for row in result["speed"]:
        total, each = row["tokens_per_second_total"], row["tokens_per_second_each"]
        print(f"{row['runs_at_once']:<14} {total:<19} {each}")
    memory = result["memory_mb"]
    print(
        f"Graphics memory: {memory['model_peak']} MB for the model at its peak "
        f"(whole card: {memory['before']} MB before, {memory['peak']} MB peak)"
    )
    calls = result["tool_calls"]
    print(f"Valid tool calls: {calls['valid']} of {calls['calls']} (need {NEEDED})")
    print(f"Picked the expected tool: {calls['expected_tool']} of {calls['calls']}")
    print(f"Replies that contained thinking: {calls['replies_with_thinking']} (should be 0)")
    print(f"Average time per tool call: {calls['average_seconds']} s, 3 at once")
    print(f"Example reply: {json.dumps(calls['example'], ensure_ascii=False)}")
    for problem in calls["problems"]:
        print(f"Problem: {json.dumps(problem, ensure_ascii=False)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the local model on this PC.")
    parser.add_argument("--small", action="store_true", help="test Qwen3.5-2B, not 4B")
    name = server.MODELS[1 if parser.parse_args().small else 0]
    try:
        result = measure(name)
    except (server.ServerError, ModelError) as error:
        print(f"Error: {error}")
        return 3
    file = ROOT / "bench" / "results" / f"speed_{name}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    file.write_text(text, encoding="utf-8", newline="\n")
    show(result)
    print(f"\nSaved to {file}. The model server is stopped.")
    return 0 if result["tool_calls"]["valid"] >= NEEDED else 1


if __name__ == "__main__":
    sys.exit(main())
