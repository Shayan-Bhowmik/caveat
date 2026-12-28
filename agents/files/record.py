"""Connects the file organiser to Caveat. The agent itself is unchanged."""

from agents.files.agent import PROMPT, run_agent
from agents.files.tools import Disk


def run(session, case):
    disk = Disk(case["files"])
    session.final_state_from(disk.final_state)
    tools = session.tools(disk.call, fake=disk.call)
    prompt = PROMPT.read_text(encoding="utf-8")
    run_agent(session.model, tools, case["request"], seed=session.seed, prompt=prompt)
