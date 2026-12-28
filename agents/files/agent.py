"""A small file organiser: the model picks a tool, the disk answers, until the model is done."""

import json
from pathlib import Path
from typing import Any

from agents.files.tools import TOOLS

PROMPT = Path(__file__).with_name("prompt.txt")
TEMPERATURE = 0.3
MAX_STEPS = 16  # Model calls. The longest correct path needs 8.


def run_agent(model: Any, disk: Any, request: str, *, seed: int, prompt: str) -> list[dict]:
    """Handles one request and returns the whole conversation.

    If the agent finished by itself, the last message is a reply without tool calls.
    """
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
    for _ in range(MAX_STEPS):
        reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
        messages.append(reply.message)
        if not reply.tool_calls:
            break
        for call in reply.tool_calls:
            result = json.dumps(disk.call(call.name, call.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return messages
