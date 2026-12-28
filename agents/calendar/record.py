"""Connects the calendar assistant to Caveat. The agent itself is unchanged."""

from agents.calendar.agent import PROMPT, run_agent
from agents.calendar.tools import Calendar


def run(session, case):
    calendar = Calendar(case["events"])
    session.final_state_from(calendar.final_state)
    tools = session.tools(calendar.call, fake=calendar.call)
    prompt = PROMPT.read_text(encoding="utf-8")
    run_agent(session.model, tools, case["request"], seed=session.seed, prompt=prompt)
