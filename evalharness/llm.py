"""LLM transport: OpenAI-compatible HTTP backend + deterministic mock backend.

Every call goes through the cassette store, so agent-side changes replay the
exact same model responses. `MockBackend` is a scripted model that makes the
whole harness runnable offline and deterministic; it is not a stub that returns
constants — it plays a mediocre ReAct policy and exhibits the failure modes the
platform is supposed to explain.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from .cassette import CassetteStore, request_key
from .util import estimate_tokens

# USD per 1M tokens: (input, output). DeepSeek public list price, Jan 2025.
PRICING: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o-mini": (0.15, 0.60),
    "mock-support-model": (0.27, 1.10),
    "mock-judge": (0.27, 1.10),
}


@dataclass
class LLMResponse:
    text: str
    model: str
    in_tokens: int = 0
    out_tokens: int = 0
    cost_usd: float = 0.0
    finish_reason: str = "stop"
    usage_source: str = "estimated"
    raw: dict[str, Any] = field(default_factory=dict)


class Backend(Protocol):
    def complete(self, request: dict[str, Any]) -> dict[str, Any]: ...


class MockBackend:
    """Deterministic scripted model. See evalharness/mock_model.py."""

    def __init__(self, model: str = "mock-support-model"):
        from .mock_model import respond

        self.model = model
        self._respond = respond

    def complete(self, request: dict[str, Any]) -> dict[str, Any]:
        return self._respond(request)


class OpenAIBackend:
    """Any OpenAI-compatible /chat/completions endpoint."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 120.0,
    ):
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.deepseek.com").rstrip("/")
        self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.timeout = timeout

    def complete(self, request: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError(
                "No API key: set DEEPSEEK_API_KEY or OPENAI_API_KEY, or use --backend mock"
            )
        import httpx

        payload = {
            "model": request["model"],
            "messages": request["messages"],
            "temperature": request.get("temperature", 0.0),
            "max_tokens": request.get("max_tokens"),
        }
        if request.get("tools"):
            payload["tools"] = _openai_tools(request["tools"])
        if request.get("seed") is not None:
            payload["seed"] = request["seed"]
        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        return {
            "text": _openai_text(choice),
            "finish_reason": choice.get("finish_reason", "stop"),
            "in_tokens": int(usage.get("prompt_tokens", 0)),
            "out_tokens": int(usage.get("completion_tokens", 0)),
            "usage_source": "provider",
            "raw": data,
        }


def _openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Accept both the harness spec and the OpenAI function-tool envelope."""
    wrapped: list[dict[str, Any]] = []
    for spec in tools:
        if spec.get("type") == "function" and "function" in spec:
            wrapped.append(spec)
            continue
        wrapped.append(
            {
                "type": "function",
                "function": {
                    "name": spec.get("name", ""),
                    "description": spec.get("description", ""),
                    "parameters": spec.get("parameters") or {"type": "object", "properties": {}},
                },
            }
        )
    return wrapped


def _openai_text(choice: dict[str, Any]) -> str:
    """Prefer native tool_calls; convert the first call into our ReAct JSON."""
    message = choice.get("message") or {}
    calls = message.get("tool_calls") or []
    if calls:
        call = calls[0]
        function = call.get("function") or {}
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError:
            arguments = {}
        return json.dumps(
            {
                "thought": message.get("content") or "",
                "action": function.get("name", ""),
                "args": arguments,
            },
            ensure_ascii=False,
        )
    return message.get("content") or ""


def price_for(model: str, in_tokens: int, out_tokens: int) -> float:
    base = model.split("@")[0]
    for name, (pin, pout) in PRICING.items():
        if base.startswith(name):
            return (in_tokens * pin + out_tokens * pout) / 1_000_000
    return (in_tokens * 0.27 + out_tokens * 1.10) / 1_000_000


class LLMClient:
    def __init__(
        self,
        *,
        backend: Backend,
        cassettes: CassetteStore,
        model: str,
        default_temperature: float = 0.0,
        max_tokens: int = 1024,
    ):
        self.backend = backend
        self.cassettes = cassettes
        self.model = model
        self.default_temperature = default_temperature
        self.max_tokens = max_tokens

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        seed: int | None = 0,
        max_tokens: int | None = None,
        model: str | None = None,
    ) -> LLMResponse:
        request: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "tools": tools or [],
            "temperature": self.default_temperature if temperature is None else temperature,
            "seed": seed,
            "max_tokens": max_tokens or self.max_tokens,
        }
        key = request_key(request)
        response, replayed = self.cassettes.get_or_call(
            key, request, lambda: self.backend.complete(request)
        )
        in_tokens = int(response.get("in_tokens") or 0)
        out_tokens = int(response.get("out_tokens") or 0)
        usage_source = response.get("usage_source", "estimated")
        if usage_source == "estimated":
            in_tokens = estimate_tokens(
                json.dumps(request["messages"], ensure_ascii=False)
                + json.dumps(request.get("tools") or [], ensure_ascii=False)
            )
            out_tokens = estimate_tokens(response.get("text", ""))
        return LLMResponse(
            text=response.get("text", ""),
            model=request["model"],
            in_tokens=in_tokens,
            out_tokens=out_tokens,
            cost_usd=price_for(request["model"], in_tokens, out_tokens),
            finish_reason=response.get("finish_reason", "stop"),
            usage_source=usage_source,
            raw={"replayed": replayed, **{k: v for k, v in response.items() if k != "text"}},
        )


def build_client(
    *,
    backend: str = "mock",
    model: str | None = None,
    cassette_dir: str = "cassettes",
    mode: str = "auto",
) -> LLMClient:
    model = model or ("mock-support-model" if backend == "mock" else "deepseek-chat")
    store = CassetteStore(cassette_dir, mode=mode)
    if backend == "mock":
        impl: Backend = MockBackend(model)
    elif backend == "openai":
        impl = OpenAIBackend()
    else:
        raise ValueError(f"unknown backend: {backend}")
    return LLMClient(backend=impl, cassettes=store, model=model)
