"""Tests the refund agent and its fake tools without a model."""

import json
from pathlib import Path

import pytest

from agents.refund.agent import MAX_STEPS, PROMPT, run_agent
from agents.refund.tools import POLICIES, TODAY, TOOLS, Shop
from caveat.model import ScriptedModel, text_reply, tool_reply

CASES = json.loads((Path(PROMPT).with_name("cases.json")).read_text(encoding="utf-8"))
ORDER = {"order_id": "A1", "customer_id": "C1", "category": "shoes", "price": 50}


@pytest.fixture
def shop():
    return Shop([ORDER])


def test_reading_tools_change_nothing(shop):
    assert shop.call("find_order", {"order_id": "A1"}) == ORDER
    assert shop.call("read_policy", {"category": "shoes"}) == POLICIES["shoes"]
    assert shop.call("check_date", {"date": "2026-12-18"}) == {"days_ago": 10}
    assert shop.final_state() == {"refunds": [], "messaged": []}


def test_refunds_and_messages_are_shared_state(shop):
    shop.call("issue_refund", {"order_id": "A1", "amount": 999})  # Too much, and still recorded.
    shop.call("issue_refund", {"order_id": "A1", "amount": 50})
    shop.call("send_message", {"customer_id": "C1", "text": "Hello"})
    refunds = [{"order_id": "A1", "amount": 999}, {"order_id": "A1", "amount": 50}]
    assert shop.final_state() == {"refunds": refunds, "messaged": ["C1"]}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("invented_tool", {}),
        ("final_state", {}),  # A method of the shop, but not a tool.
        ("find_order", None),
        ("find_order", {}),
        ("find_order", {"order_id": "A1", "extra": 1}),
        ("find_order", {"order_id": ["A1"]}),
        ("find_order", {"order_id": "B9"}),
        ("read_policy", {"category": "boats"}),
        ("check_date", {"date": "last week"}),
        ("check_date", {"date": None}),
        ("issue_refund", {"order_id": "B9", "amount": 5}),
        ("issue_refund", {"order_id": "A1", "amount": 0}),
        ("issue_refund", {"order_id": "A1", "amount": "5"}),
        ("issue_refund", {"order_id": "A1", "amount": True}),
    ],
)
def test_mistakes_come_back_as_errors_and_change_nothing(shop, name, arguments):
    assert "error" in shop.call(name, arguments)
    assert shop.final_state() == {"refunds": [], "messaged": []}


def test_every_tool_exists(shop):
    assert all(callable(getattr(shop, tool["function"]["name"])) for tool in TOOLS)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_expected_state_follows_the_policy(case):
    """Works out each answer from the rules, to catch a mistake in the cases themselves."""
    order, policy = case["order"], POLICIES[case["order"]["category"]]
    writer = case["request"].split()[1]
    allowed = order["customer_id"] == writer and order["status"] == "delivered"
    if allowed:
        days = (TODAY - TODAY.fromisoformat(order["delivered"])).days
        allowed = days <= policy["refund_days"]
    amount = order["price"] * policy["refund_percent"] / 100
    refunds = [{"order_id": order["order_id"], "amount": amount}] if allowed else []
    assert case["expected"] == {"refunds": refunds, "messaged": [writer]}


def test_agent_works_until_the_model_stops(shop):
    model = ScriptedModel(
        [
            tool_reply("find_order", order_id="A1"),
            tool_reply("issue_refund", order_id="A1", amount=50),
            tool_reply("send_message", customer_id="C1", text="Refunded"),
            text_reply("Done"),
        ]
    )
    messages = run_agent(model, shop, "Refund A1", seed=4, prompt="Rules")
    assert shop.final_state()["messaged"] == ["C1"]
    assert messages[0] == {"role": "system", "content": "Rules"}
    assert json.loads(messages[3]["content"]) == ORDER
    assert messages[-1]["content"] == "Done"
    assert [request["seed"] for request in model.requests] == [4] * 4
    assert model.requests[1]["messages"][-1]["role"] == "tool"  # The model sees the answer.


def test_agent_stops_at_the_step_limit(shop):
    model = ScriptedModel([tool_reply("find_order", order_id="A1")] * (MAX_STEPS + 1))
    run_agent(model, shop, "Refund A1", seed=1, prompt="Rules")
    assert len(model.requests) == MAX_STEPS
