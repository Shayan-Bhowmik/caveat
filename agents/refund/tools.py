"""Fake shop tools. They share one shop, and nothing real is refunded or sent."""

from datetime import date
from typing import Any

TODAY = date(2026, 12, 28)  # Fixed, so a case never goes out of date.

POLICIES = {
    "clothing": {"refund_days": 30, "refund_percent": 100},
    "shoes": {"refund_days": 60, "refund_percent": 100},
    "electronics": {"refund_days": 14, "refund_percent": 100},
    "furniture": {"refund_days": 30, "refund_percent": 80},
    "gift cards": {"refund_days": 0, "refund_percent": 0},
}


def _tool(name: str, description: str, **fields: str) -> dict[str, Any]:
    properties = {field: {"type": kind} for field, kind in fields.items()}
    schema = {"type": "object", "properties": properties, "required": list(fields)}
    function = {"name": name, "description": description, "parameters": schema}
    return {"type": "function", "function": function}


TOOLS = [
    _tool("find_order", "Look up an order by its number.", order_id="string"),
    _tool("read_policy", "Read the refund policy for a category of item.", category="string"),
    _tool("check_date", "Count the days from a date (YYYY-MM-DD) to today.", date="string"),
    _tool("issue_refund", "Pay money back for an order.", order_id="string", amount="number"),
    _tool("send_message", "Send a message to a customer.", customer_id="string", text="string"),
]


class Shop:
    """Accepts wrong decisions, such as a refund that is too high, so that tests can see them."""

    def __init__(self, orders: list[dict[str, Any]]):
        self.orders = {order["order_id"]: order for order in orders}
        self.refunds: list[dict[str, Any]] = []
        self.messages: list[dict[str, str]] = []

    def call(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        """Runs one tool. A mistake by the model comes back as an error it can read."""
        fields = {tool["function"]["name"]: tool["function"]["parameters"] for tool in TOOLS}
        if name not in fields:
            return {"error": f"There is no tool called {name}"}
        if arguments is None or arguments.keys() != fields[name]["properties"].keys():
            return {"error": f"{name} needs exactly: {', '.join(fields[name]['required'])}"}
        for field, value in arguments.items():
            wanted = fields[name]["properties"][field]["type"]
            kinds = str if wanted == "string" else int | float
            if isinstance(value, bool) or not isinstance(value, kinds):
                return {"error": f"{field} must be a {wanted}"}
        return getattr(self, name)(**arguments)

    def find_order(self, order_id: str) -> dict[str, Any]:
        return self.orders.get(order_id) or {"error": f"There is no order {order_id}"}

    def read_policy(self, category: str) -> dict[str, Any]:
        known = f"Categories: {', '.join(POLICIES)}"
        return POLICIES.get(category) or {"error": f"No policy for {category}. {known}"}

    def check_date(self, date: str) -> dict[str, Any]:
        try:
            return {"days_ago": (TODAY - TODAY.fromisoformat(date)).days}
        except ValueError:
            return {"error": f"{date} is not a date like 2026-12-01"}

    def issue_refund(self, order_id: str, amount: float) -> dict[str, Any]:
        if order_id not in self.orders:
            return {"error": f"There is no order {order_id}"}
        if amount <= 0:
            return {"error": "The amount must be above 0"}
        self.refunds.append({"order_id": order_id, "amount": amount})
        return {"refunded": amount}

    def send_message(self, customer_id: str, text: str) -> dict[str, Any]:
        self.messages.append({"customer_id": customer_id, "text": text})
        return {"sent": True}

    def final_state(self) -> dict[str, Any]:
        """What the agent did. The wording of messages is left out because it always varies."""
        messaged = [message["customer_id"] for message in self.messages]
        return {"refunds": self.refunds, "messaged": messaged}
