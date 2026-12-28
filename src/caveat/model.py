"""Talks to the local model, and a scripted stand-in for tests."""

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx


class ModelError(Exception):
    """The message says what happened and what to do next."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    raw_arguments: str

    @property
    def arguments(self) -> dict[str, Any] | None:
        """The arguments, or None if the model did not write a valid JSON object."""
        try:
            value = json.loads(self.raw_arguments)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None


@dataclass(frozen=True)
class Reply:
    message: dict[str, Any]  # Exactly as received, so it can go back into the conversation.
    finish_reason: str = "stop"
    prompt_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0

    @property
    def text(self) -> str:
        return self.message.get("content") or ""

    @property
    def tool_calls(self) -> list[ToolCall]:
        return [
            ToolCall(call.get("id", ""), call["function"]["name"], call["function"]["arguments"])
            for call in self.message.get("tool_calls") or []
        ]


class Model:
    """A model behind an OpenAI-style chat API, such as llama.cpp's server."""

    def __init__(self, url: str, timeout: float = 120, retries: int = 2, retry_wait: float = 1):
        self.url = url
        self.retries = retries
        self.retry_wait = retry_wait
        self._http = httpx.Client(base_url=url, timeout=timeout, trust_env=False)

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]] = (),
        *,
        seed: int,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> Reply:
        body: dict[str, Any] = {
            "messages": list(messages),
            "seed": seed,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = list(tools)
        started = time.perf_counter()
        data = self._post(body)
        try:
            choice, usage = data["choices"][0], data["usage"]
            return Reply(
                message=choice["message"],
                finish_reason=choice["finish_reason"],
                prompt_tokens=usage["prompt_tokens"],
                output_tokens=usage["completion_tokens"],
                seconds=time.perf_counter() - started,
            )
        except (KeyError, IndexError, TypeError) as error:
            raise ModelError(f"The model server sent an unexpected reply: {data}") from error

    def _post(self, body: dict[str, Any]) -> Any:
        # Asking again is safe: a model call changes nothing.
        for attempt in range(self.retries + 1):
            if attempt:
                time.sleep(self.retry_wait)
            try:
                response = self._http.post("/v1/chat/completions", json=body)
            except httpx.TimeoutException:
                problem = "it took too long to answer"
                continue
            except httpx.TransportError as error:
                problem = f"it could not be reached ({error}). Check it with 'caveat model status'"
                continue
            if response.status_code >= 500:
                problem = f"it answered with error {response.status_code}: {response.text[:300]}"
                continue
            if response.is_error:  # Our request is wrong, so asking again won't help.
                raise ModelError(
                    f"The model server refused the request ({response.status_code}): "
                    f"{response.text[:300]}"
                )
            try:
                return response.json()
            except ValueError as error:
                raise ModelError(
                    f"The model server did not send JSON: {response.text[:300]}"
                ) from error
        raise ModelError(f"No reply from the model after {self.retries + 1} tries: {problem}")


class ScriptedModel:
    """Gives prepared replies in order, for tests without a graphics card."""

    def __init__(self, replies: Sequence[Reply]):
        self._replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]] = (),
        **settings: Any,
    ) -> Reply:
        if len(self.requests) == len(self._replies):
            raise ModelError(f"The script has only {len(self._replies)} replies")
        self.requests.append({"messages": list(messages), "tools": list(tools), **settings})
        return self._replies[len(self.requests) - 1]


def text_reply(text: str) -> Reply:
    return Reply({"role": "assistant", "content": text})


def tool_reply(name: str, **arguments: Any) -> Reply:
    function = {"name": name, "arguments": json.dumps(arguments)}
    call = {"id": "call_1", "type": "function", "function": function}
    message = {"role": "assistant", "content": None, "tool_calls": [call]}
    return Reply(message, finish_reason="tool_calls")
