"""Optional LLM providers. Model IDs always come from configuration, never from code."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Protocol

import httpx

from ..config import Settings

log = logging.getLogger("ai.llm")


class LLMError(Exception):
    pass


class LLMConfigurationError(LLMError):
    pass


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate_json(self, system: str, user: str) -> dict: ...


_shared_http_client: httpx.AsyncClient | None = None


def _http_client() -> httpx.AsyncClient:
    global _shared_http_client
    if _shared_http_client is None or _shared_http_client.is_closed:
        _shared_http_client = httpx.AsyncClient(
            limits=httpx.Limits(max_connections=40, max_keepalive_connections=20, keepalive_expiry=30),
        )
    return _shared_http_client


async def close_http_client() -> None:
    global _shared_http_client
    if _shared_http_client is not None:
        await _shared_http_client.aclose()
        _shared_http_client = None


def configured_provider(provider: LLMProvider | None, settings: Settings) -> LLMProvider | None:
    if provider is None and not settings.llm_allow_deterministic_fallback:
        raise LLMConfigurationError(
            "A real LLM provider is required. Configure LLM_PROVIDER, LLM_MODEL, and its API key."
        )
    return provider


def parse_json(content: str) -> dict:
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LLMError("model did not return valid JSON") from exc
    if not isinstance(data, dict):
        raise LLMError("model JSON was not an object")
    return data


async def _post(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    for attempt in range(2):
        try:
            response = await _http_client().post(url, json=payload, headers=headers, timeout=timeout)
        except httpx.HTTPError as exc:
            if attempt == 0:
                await asyncio.sleep(0.2)
                continue
            raise LLMError(f"network error: {type(exc).__name__}") from exc
        if response.status_code in {408, 429} or response.status_code >= 500:
            if attempt == 0:
                retry_after = response.headers.get("Retry-After", "")
                try:
                    delay = min(max(float(retry_after), 0.0), 1.0)
                except ValueError:
                    delay = 0.2
                await asyncio.sleep(delay)
                continue
        if response.status_code >= 400:
            raise LLMError(f"provider returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise LLMError("provider returned non-JSON body") from exc
    raise LLMError("provider request failed after retry")


class GroqProvider:
    name = "groq"
    url = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: float, max_completion_tokens: int = 4096):
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.max_completion_tokens = max_completion_tokens

    async def generate_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model, "temperature": 0.2, "response_format": {"type": "json_object"},
            "max_completion_tokens": self.max_completion_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        data = await _post(self.url, {"Authorization": "Bearer " + self.api_key}, payload, self.timeout)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected provider response shape") from exc
        return parse_json(content)


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float, max_completion_tokens: int = 4096):
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.max_completion_tokens = max_completion_tokens

    async def generate_json(self, system: str, user: str) -> dict:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "maxOutputTokens": self.max_completion_tokens,
            },
        }
        data = await _post(url, {"x-goog-api-key": self.api_key}, payload, self.timeout)
        try:
            content = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected provider response shape") from exc
        return parse_json(content)


class OpenRouterProvider(GroqProvider):
    name = "openrouter"
    url = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: float, site_url: str, app_name: str,
                 max_completion_tokens: int = 4096):
        super().__init__(api_key, model, timeout, max_completion_tokens)
        self.site_url, self.app_name = site_url, app_name

    async def generate_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model, "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "max_completion_tokens": self.max_completion_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        headers = {"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json",
                   "X-Title": self.app_name}
        if self.site_url:
            headers["HTTP-Referer"] = self.site_url
        data = await _post(self.url, headers, payload, self.timeout)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected provider response shape") from exc
        return parse_json(content)


def get_provider(settings: Settings, model_override: str = "") -> LLMProvider | None:
    name = settings.llm_provider
    model = model_override or settings.llm_model
    if name in ("", "none"):
        return None
    if not model:
        log.warning("LLM_PROVIDER=%s but LLM_MODEL is empty", name)
        return None
    if name == "groq" and settings.groq_api_key:
        return GroqProvider(settings.groq_api_key, model, settings.llm_timeout, settings.llm_max_completion_tokens)
    if name == "gemini" and settings.gemini_api_key:
        return GeminiProvider(settings.gemini_api_key, model, settings.llm_timeout, settings.llm_max_completion_tokens)
    if name == "openrouter" and settings.openrouter_api_key:
        return OpenRouterProvider(settings.openrouter_api_key, model, settings.llm_timeout,
                                  settings.openrouter_site_url, settings.openrouter_app_name,
                                  settings.llm_max_completion_tokens)
    log.warning("LLM provider %s is not configured correctly", name)
    return None
