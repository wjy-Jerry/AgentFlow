import asyncio
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

import httpx
from opentelemetry import trace

from .telemetry import tracer


@dataclass(frozen=True)
class Model:
    url: str
    name: str
    key: str = ""
    max_tokens: int = 512
    json_schema: bool = False
    protocol: str = "chat"


class InferenceError(ValueError):
    def __init__(self, code, usage=None, partial=""):
        super().__init__(code)
        self.code = code
        self.usage = usage or {}
        self.partial = partial


def models() -> dict[str, Model]:
    profiles = {
        alias: Model(
            url=profile["url"], name=profile["name"], key=os.getenv(profile.get("key_env", "AF_MODEL_KEY"), ""),
            max_tokens=min(2000, max(128, int(profile.get("max_tokens", 512)))),
            json_schema=bool(profile.get("json_schema", False)),
            protocol=profile.get("protocol", "chat")
        )
        for alias, profile in json.loads(os.getenv("AF_MODEL_PROFILES") or "{}").items()
    }
    if os.getenv("AF_MODEL_URL") and os.getenv("AF_MODEL_NAME"):
        profiles.setdefault("default", Model(os.environ["AF_MODEL_URL"], os.environ["AF_MODEL_NAME"], os.getenv("AF_MODEL_KEY", "")))
    return profiles


async def _chat(model, messages, max_tokens, structured, temperature):
    text = []
    usage = {}
    finish = None
    payload = {
        "model": model.name, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
        "stream": True, "stream_options": {"include_usage": True},
    }
    completion = model.protocol == "sqlcoder" and not structured
    route = "/completions" if completion else "/chat/completions"
    if completion:
        payload.pop("messages")
        payload.update(prompt=messages[-1]["content"], stop=["```", "###"])
    if structured:
        payload["response_format"] = structured if isinstance(structured, dict) else {"type": "json_object"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(110, connect=4), trust_env=False) as client:
        async with client.stream("POST", model.url.rstrip("/") + route,
                                 headers={"Authorization": "Bearer " + (model.key or "local")}, json=payload) as response:
            if response.status_code != 200:
                raise InferenceError("provider_http_" + str(response.status_code))
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                item = line[5:].strip()
                if item == "[DONE]":
                    break
                event = json.loads(item)
                if event.get("usage"):
                    usage = {key: event["usage"][key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                             if isinstance(event["usage"].get(key), int)}
                for choice in event.get("choices", []):
                    text.append((choice.get("text") if completion else choice.get("delta", {}).get("content")) or "")
                    finish = choice.get("finish_reason") or finish
    result = "".join(text)
    if finish == "length":
        raise InferenceError("output_truncated", usage, result)
    if finish != "stop" or not result.strip():
        raise InferenceError("incomplete_response", usage, result)
    return result, usage


async def _interruptible(model, messages, max_tokens, structured, temperature, cancelled):
    operation = asyncio.create_task(_chat(model, messages, max_tokens, structured, temperature))
    try:
        async with asyncio.timeout(85):
            while not operation.done():
                await asyncio.wait({operation}, timeout=0.35 if cancelled else 85)
                if cancelled and not operation.done() and await asyncio.to_thread(cancelled):
                    raise InferenceError("cancelled")
            return await operation
    finally:
        if not operation.done():
            operation.cancel()
            await asyncio.gather(operation, return_exceptions=True)


def chat(model: Model, system, user, *, stage, max_tokens=None, structured=True, temperature=0,
         cancelled: Callable[[], bool] | None = None):
    started = perf_counter()
    usage = {}
    with tracer.start_as_current_span("agentflow.model." + stage, kind=trace.SpanKind.CLIENT,
                                      attributes={"gen_ai.request.model": model.name}) as span:
        try:
            with_limit = min(model.max_tokens, max_tokens) if max_tokens else model.max_tokens
            messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            content, usage = asyncio.run(_interruptible(model, messages, with_limit, structured, temperature, cancelled))
            return content, usage
        except InferenceError as exc:
            usage = exc.usage
            span.set_attribute("error.type", exc.code)
            raise
        except (httpx.HTTPError, ValueError, TimeoutError) as exc:
            raise InferenceError(type(exc).__name__) from exc
        finally:
            usage["elapsed_ms"] = round((perf_counter() - started) * 1000, 2)
            span.set_attribute("agentflow.model.elapsed_ms", usage["elapsed_ms"])
            for name, attribute in (("prompt_tokens", "gen_ai.usage.input_tokens"),
                                    ("completion_tokens", "gen_ai.usage.output_tokens")):
                if name in usage:
                    span.set_attribute(attribute, usage[name])
