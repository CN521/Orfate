import asyncio
import json

import httpx
import pytest

from app.reading_ai import inputs as reading_inputs_mod
from app.reading_ai import workflow
from app.reading_ai.provider import FixtureProvider, OpenAIProvider

SAMPLE_INPUTS = {
    "pillars": {
        "year": "Geng-Wu",
        "month": "Ren-Wu",
        "day": "Jia-Zi",
        "hour": "Geng-Wu",
    },
    "pillar_alternatives": [],
    "pattern": "balanced",
    "basis": "seasonal",
    "tiers_display": {
        "wood": "ping",
        "fire": "ji",
        "earth": "ping",
        "metal": "xi",
        "water": "yong",
    },
    "chart_composition": {
        "wood": 15,
        "fire": 40,
        "earth": 15,
        "metal": 15,
        "water": 15,
    },
    "natal_demand": {"wood": 10, "fire": 0, "earth": 10, "metal": 30, "water": 50},
    "current_demand": None,
    "dayun": None,
    "liunian": None,
    "urgency": None,
    "robust": False,
    "language": "en",
    "subject": "you",
}


def test_openai_provider_streams_sse_and_sends_structured_payload():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content.decode("utf-8"))
        sse = (
            'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"Water brings calm "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"and steadiness."}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse.encode("utf-8"),
        )

    provider = OpenAIProvider(
        "deepseek-chat",
        "Write a reflective interpretation.",
        api_key="openai-test-fixture-value",
        base_url="https://api.deepseek.com/v1/",
        transport=httpx.MockTransport(handler),
    )

    async def collect():
        return [
            part
            async for part in provider.generate("reading", SAMPLE_INPUTS, stream=True)
        ]

    parts = asyncio.run(collect())
    assert parts == ["Water brings calm ", "and steadiness."]
    assert seen["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert seen["auth"] == "Bearer openai-test-fixture-value"
    assert seen["body"]["model"] == "deepseek-chat"
    assert seen["body"]["stream"] is True
    assert seen["body"]["messages"][0]["role"] == "system"
    assert json.loads(seen["body"]["messages"][1]["content"]) == SAMPLE_INPUTS


def test_openai_provider_rejects_missing_key_http_url_and_redacts_errors():
    async def drain(provider):
        return [
            part
            async for part in provider.generate("reading", SAMPLE_INPUTS, stream=True)
        ]

    no_key = OpenAIProvider("gpt-4o-mini", "Prompt", api_key="")
    with pytest.raises(RuntimeError, match="not configured"):
        asyncio.run(drain(no_key))

    insecure = OpenAIProvider(
        "gpt-4o-mini",
        "Prompt",
        api_key="openai-fixture-do-not-leak",
        base_url="http://api.example.com/v1",
    )
    with pytest.raises(ValueError, match="HTTPS"):
        asyncio.run(drain(insecure))

    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            502, text="openai-fixture-do-not-leak upstream failure detail"
        )

    failing = OpenAIProvider(
        "gpt-4o-mini",
        "Prompt",
        api_key="openai-fixture-do-not-leak",
        transport=httpx.MockTransport(fail_handler),
    )
    with pytest.raises(RuntimeError) as exc:
        asyncio.run(drain(failing))
    assert "HTTP 502" in str(exc.value)
    assert "openai-fixture-do-not-leak" not in str(exc.value)
    assert "upstream failure detail" not in str(exc.value)


def test_workflow_create_provider_supports_openai(monkeypatch):
    monkeypatch.setenv("ORFATE_AI_API_KEY", "openai-env-fixture")
    monkeypatch.setenv("ORFATE_AI_BASE_URL", "https://openrouter.ai/api/v1")
    provider = workflow.create_provider(
        {"provider": "openai", "model": "openai/gpt-4o-mini", "prompt": "Be concise."}
    )
    assert isinstance(provider, OpenAIProvider)
    assert provider.model == "openai/gpt-4o-mini"
    assert provider.base_url == "https://openrouter.ai/api/v1"

    with pytest.raises(ValueError):
        workflow.create_provider(
            {"provider": "unknown", "model": "x", "prompt": "Be concise."}
        )


def test_bilingual_zh_prompt_fallback_and_fixture():
    assert reading_inputs_mod.normalize_lang("zh-CN") == "zh"
    assert reading_inputs_mod.normalize_lang("ZH") == "zh"
    assert reading_inputs_mod.normalize_lang("en-US") == "en"
    assert reading_inputs_mod.normalize_lang(None) == "en"

    en_versions = {
        "default": "Draft copy · default en",
        "robust": "Draft copy · robust en",
        "uncertain": "Draft copy · uncertain en",
        "no_current": "Draft copy · no_current en",
    }
    res = {"no_recommendation": False, "current_demand": {"x": 1}, "mode": "accurate"}
    zh_fb = reading_inputs_mod.fallback_copy(en_versions, res, lang="zh")
    assert "解读参考" in zh_fb
    assert (
        reading_inputs_mod.fallback_copy(en_versions, res, lang="en")
        == "Draft copy · default en"
    )

    seen_prompt = {}

    def zh_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_prompt["system"] = body["messages"][0]["content"]
        sse = (
            'data: {"choices":[{"delta":{"content":"此盘以水为用，"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"温和承托。"}}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=sse.encode("utf-8"))

    zh_inputs = dict(SAMPLE_INPUTS, language="zh")
    provider = OpenAIProvider(
        "deepseek-chat",
        "Base prompt.",
        api_key="openai-zh-fixture",
        base_url="https://api.deepseek.com/v1",
        transport=httpx.MockTransport(zh_handler),
    )
    parts = asyncio.run(_collect(provider.generate("reading", zh_inputs, stream=True)))
    assert "".join(parts) == "此盘以水为用，温和承托。"
    assert "Simplified Chinese" in seen_prompt["system"]

    fx_parts = asyncio.run(
        _collect(
            FixtureProvider("local-v1", "p").generate(
                "reading", zh_inputs, stream=False
            )
        )
    )
    assert "本地预览" in "".join(fx_parts)


async def _collect(iterator):
    return [part async for part in iterator]
