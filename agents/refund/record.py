"""Connects the refund agent to Caveat. The agent itself is unchanged."""

from agents.refund.agent import PROMPT, run_agent
from agents.refund.tools import Shop


def run(session, case):
    shop = Shop([case["order"]])
    session.final_state_from(shop.final_state)
    tools = session.tools(shop.call, fake=shop.call)
    prompt = PROMPT.read_text(encoding="utf-8")
    run_agent(session.model, tools, case["request"], seed=session.seed, prompt=prompt)
