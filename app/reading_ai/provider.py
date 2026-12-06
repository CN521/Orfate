import asyncio
import json
import os
from collections.abc import AsyncIterator, Mapping
from typing import Protocol

import httpx

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


class Provider(Protocol):
    def generate(
        self, purpose: str, inputs: Mapping, stream: bool
    ) -> AsyncIterator[str]: ...


class FixtureProvider:
    """Local, deterministic prose used to exercise the live writing contract."""

    def __init__(self, model: str, prompt: str):
        self.model = model
        self.prompt = prompt

    async def generate(self, purpose, inputs, stream):
        if purpose != "reading" or not self.prompt or not self.model:
            raise ValueError("Unsupported interpretation configuration")
        tiers = inputs["tiers_display"]
        element = next(
            (name.capitalize() for name, tier in tiers.items() if tier == "yong"), None
        )
        subject = "you" if inputs["subject"] == "you" else "this person"
        prose = [
            "Local preview · ",
            f"The reading points to {element} as a source of support for {subject}. "
            if element
            else "This reading leaves the source of support open. ",
            "Begin by noticing how the elements show up in the composition. ",
            "When a detail is uncertain, give more weight to the patterns that hold across the possible charts."
            if inputs["robust"]
            else "Let the composition guide your attention to the balance between the elements.",
        ]
        if not stream:
            yield "".join(prose)
            return
        for part in prose:
            await asyncio.sleep(0.3)
            yield part


class OpenAIProvider:
    """Streaming adapter for OpenAI and OpenAI-compatible Chat Completions APIs."""

    def __init__(
        self,
        model: str,
        prompt: str,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.model = model
        self.prompt = prompt
        self.api_key = (
            api_key
            if api_key is not None
            else os.environ.get("ORFATE_AI_API_KEY", "").strip()
        )
        raw_url = (
            base_url
            if base_url is not None
            else os.environ.get("ORFATE_AI_BASE_URL", DEFAULT_OPENAI_BASE_URL)
        ).strip()
        self.base_url = (raw_url or DEFAULT_OPENAI_BASE_URL).rstrip("/")
        self.transport = transport

    async def generate(self, purpose, inputs, stream):
        if purpose != "reading" or not self.prompt or not self.model:
            raise ValueError("Unsupported interpretation configuration")
        if not self.api_key:
            raise RuntimeError("AI provider API key is not configured")
        if not self.base_url.startswith("https://"):
            raise ValueError("AI provider base URL must use HTTPS")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        dict(inputs), ensure_ascii=False, separators=(",", ":")
                    ),
                },
            ],
            "stream": bool(stream),
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
        }
        timeout = httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=5.0)
        endpoint = f"{self.base_url}/chat/completions"

        async with httpx.AsyncClient(
            timeout=timeout, transport=self.transport
        ) as client:
            if not stream:
                response = await client.post(endpoint, headers=headers, json=payload)
                if response.status_code != 200:
                    raise RuntimeError(
                        f"AI provider returned HTTP {response.status_code}"
                    )
                body = response.json()
                choices = body.get("choices") or []
                content = (
                    (choices[0].get("message") or {}).get("content") if choices else ""
                )
                if isinstance(content, str) and content:
                    yield content
                return

            async with client.stream(
                "POST", endpoint, headers=headers, json=payload
            ) as response:
                if response.status_code != 200:
                    raise RuntimeError(
                        f"AI provider returned HTTP {response.status_code}"
                    )
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data:
                        continue
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield content
