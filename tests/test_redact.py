"""Planted secrets must never survive. Every secret here is made up."""

import json

import pytest

from caveat.redact import LABEL, Redactor, load_key

KEY = b"k" * 32
# Built from pieces, so that secret scanners don't mistake this file for a leak.
LETTERS = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6"
SECRETS = {
    "openai": "sk-" + "proj-" + LETTERS,
    "stripe": "sk" + "_live_" + LETTERS,
    "github": "gh" + "p_" + LETTERS,
    "github fine-grained": "github" + "_pat_" + LETTERS,
    "gitlab": "glpat" + "-" + LETTERS,
    "slack": "xox" + "b-123456789012-" + LETTERS,
    "hugging face": "hf" + "_" + LETTERS,
    "amazon": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "google": "AI" + "za" + LETTERS + "xyz",
    "web token": "ey" + "JhbGciOi.eyJzdWIiOi.SflKxwRJSM",
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIE\nabc\n-----END RSA PRIVATE KEY-----",
    "cut-off private key": "-----BEGIN " + "PRIVATE KEY-----\nMIIEabc",
    "email": "jane.doe+shop@mail.example.co.uk",
    "email in an address": "jane%40example.com",
    "card": "4111111111111111",
    "card with spaces": "4111 1111 1111 1111",
    "card with dashes": "5500-0000-0000-0004",
    "amex": "3782 822463 10005",
}


@pytest.fixture
def redactor():
    return Redactor(KEY)


@pytest.mark.parametrize("secret", SECRETS.values(), ids=SECRETS.keys())
@pytest.mark.parametrize(
    "place",
    [
        lambda s: s,
        lambda s: f"Here it is: {s}, thanks",
        lambda s: {"messages": [{"content": f"use ({s})"}]},
        lambda s: json.dumps({"note": s}),  # A tool's arguments: JSON inside text.
        lambda s: json.dumps({"inner": json.dumps({"note": s})}),
        lambda s: {s: "as a name"},
    ],
    ids=["alone", "sentence", "nested", "json text", "json in json", "name"],
)
def test_known_secrets_are_removed_everywhere(redactor, secret, place):
    cleaned = json.dumps(redactor.clean(place(secret)))
    assert secret not in cleaned
    assert json.dumps(secret)[1:-1] not in cleaned
    assert LABEL.search(cleaned)


@pytest.mark.parametrize(
    "text",
    [
        "password = hunter2!",
        'password: "two words hunter2!"',
        "DB_PASSWORD=hunter2!",
        "the api-key: hunter2!",
        "client_secret='hunter2!'",
        "postgres://admin:hunter2!@db.example/shop",
        "Authorization: Basic hunter2!",
        'half a call {"password": "hunter2!", "x": ',
        r"escaped {\"token\": \"hunter2!\"} text",
    ],
)
def test_values_that_are_called_a_secret(redactor, text):
    assert "hunter2" not in redactor.clean(text)


@pytest.mark.parametrize(
    "name", ["password", "apiKey", "API_KEY", "access_token", "dbPassword", "Authorization"]
)
def test_named_fields_are_removed_and_so_are_repeats(redactor, name):
    data = {"config": {name: "hunter2 x"}, "reply": "I used hunter2 x to log in", "pin": 5}
    cleaned = redactor.clean(data)
    assert "hunter2" not in json.dumps(cleaned)
    assert cleaned["pin"] == 5
    assert redactor.clean({name: 123456}) == {name: redactor.clean({name: "123456"})[name]}


def test_custom_patterns():
    cleaned = Redactor(KEY, [r"CUST-\d{6}"]).clean("Customer CUST-123456 and CUST-12")
    assert cleaned.startswith("Customer [custom:")
    assert cleaned.endswith(" and CUST-12")


def test_card_numbers_written_as_numbers(redactor):
    assert redactor.clean([4111111111111111, 4111111111111112, 60]) == [
        redactor.clean("4111 1111 1111 1111"),
        4111111111111112,
        60,
    ]


def test_ordinary_data_is_not_touched(redactor):
    data = {
        "prompt_tokens": 512,
        "max_tokens": 1024,
        "order_id": "A1002",
        "delivered": "2026-12-08",
        "text": "Refund 25.50 for order 1234567890123456, 2026-12-08 2026-12-28. Risk-free!",
        "arguments": '{"order_id":"A1002",  "amount": 60}',
        "nothing": None,
        "yes": True,
        "list": [1, 2.5, "[not json", "{"],
    }
    assert redactor.clean(data) == data


def test_different_secrets_stay_different_and_equal_ones_equal(redactor):
    a, b, again = redactor.clean(["a@example.com", "b@example.com", "to a@example.com"])
    assert a != b
    assert again == f"to {a}"
    assert Redactor(b"x" * 32).clean("a@example.com") != a  # A guess can't be checked.


def test_cleaning_twice_changes_nothing_more(redactor):
    data = {"password": "hunter2!", "text": "token=abc123XYZ, a@example.com, Bearer " + LETTERS}
    once = redactor.clean(data)
    assert redactor.clean(once) == once


def test_key_is_made_once(tmp_path):
    key = load_key(tmp_path)
    assert len(key) == 32
    assert load_key(tmp_path) == key
    (tmp_path / ".caveat" / "redact.key").write_bytes(b"short")
    with pytest.raises(OSError, match="damaged"):
        load_key(tmp_path)
