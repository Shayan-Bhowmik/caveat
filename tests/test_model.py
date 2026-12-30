import json

import httpx
import pytest

from caveat.model import (
    ConversationRefused,
    Model,
    ModelError,
    ScriptedModel,
    text_reply,
    tool_reply,
)

HELLO = [{"role": "user", "content": "hello"}]
GOOD = {
    "choices": [
        {
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "x1",
                        "type": "function",
                        "function": {"name": "find_order", "arguments": '{"order_id": "A1"}'},
                    }
                ],
            },
        }
    ],
    "usage": {"prompt_tokens": 20, "completion_tokens": 9},
}


def model_with(*answers):
    """A client whose server gives these answers in order. Also returns the requests it got."""
    waiting, requests = list(answers), []

    def handle(request):
        requests.append(json.loads(request.content))
        answer = waiting.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    model = Model("http://test", retries=2, retry_wait=0)
    model._http = httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle))
    return model, requests


def test_reads_a_tool_call_and_sends_the_settings():
    model, requests = model_with(httpx.Response(200, json=GOOD))
    reply = model.chat(HELLO, [{"type": "function"}], seed=7, temperature=0.2)
    [call] = reply.tool_calls
    assert (call.name, call.arguments) == ("find_order", {"order_id": "A1"})
    assert (reply.text, reply.prompt_tokens, reply.output_tokens) == ("", 20, 9)
    assert requests[0]["seed"] == 7
    assert requests[0]["temperature"] == 0.2
    assert requests[0]["tools"] == [{"type": "function"}]


def test_tries_again_after_a_timeout_and_a_server_error():
    model, requests = model_with(
        httpx.ReadTimeout("slow"), httpx.Response(503), httpx.Response(200, json=GOOD)
    )
    assert model.chat(HELLO, seed=1).tool_calls
    assert requests[0] == requests[1] == requests[2]


def test_gives_up_after_the_last_try():
    model, requests = model_with(*[httpx.ConnectError("refused")] * 3)
    with pytest.raises(ModelError, match="after 3 tries.*caveat model status"):
        model.chat(HELLO, seed=1)
    assert len(requests) == 3


def conversation(arguments):
    call = {"id": "x1", "type": "function", "function": {"name": "pay", "arguments": arguments}}
    return [*HELLO, {"role": "assistant", "content": None, "tool_calls": [call]}]


def test_a_refused_unfinished_call_is_the_agents_failure():
    model, requests = model_with(httpx.Response(500, text="Failed to parse tool call"))
    with pytest.raises(ConversationRefused, match="left a tool call unfinished"):
        model.chat(conversation('{"text": "I am sorry, but'), seed=1)
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("arguments", "status"), [('{"text": "Sorry"}', 500), ('{"text": "Sorry', 503)]
)
def test_other_server_errors_are_still_the_servers_failure(arguments, status):
    model, requests = model_with(*[httpx.Response(status)] * 3)
    with pytest.raises(ModelError, match="after 3 tries"):
        model.chat(conversation(arguments), seed=1)
    assert len(requests) == 3


def test_does_not_repeat_a_wrong_request():
    model, requests = model_with(httpx.Response(400, text="bad tools"))
    with pytest.raises(ModelError, match="bad tools"):
        model.chat(HELLO, seed=1)
    assert len(requests) == 1


@pytest.mark.parametrize("answer", [{"json": {"choices": []}}, {"text": "<html>"}])
def test_strange_answers_are_errors(answer):
    model, _ = model_with(httpx.Response(200, **answer))
    with pytest.raises(ModelError):
        model.chat(HELLO, seed=1)


@pytest.mark.parametrize("raw", ['{"order_id": ', '["A1"]', ""])
def test_broken_arguments_are_none(raw):
    call = tool_reply("find_order").tool_calls[0]
    assert type(call)(call.id, call.name, raw).arguments is None


def test_scripted_model_follows_the_script_and_never_invents():
    model = ScriptedModel([tool_reply("find_order", order_id="A1"), text_reply("Done")])
    assert model.chat(HELLO, seed=1).tool_calls[0].arguments == {"order_id": "A1"}
    assert model.chat(HELLO, seed=2).text == "Done"
    assert [request["seed"] for request in model.requests] == [1, 2]
    with pytest.raises(ModelError, match="only 2 replies"):
        model.chat(HELLO, seed=3)
