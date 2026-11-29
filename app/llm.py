"""Клиенты LLM. Агент знает только интерфейс LLM.complete(): провайдера можно менять в .env."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
import logging
from itertools import count
import re
import urllib.error
import urllib.request

from .config import settings


request_timeout = ContextVar("request_timeout", default=None)


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class LLMQuotaError(LLMError):
    """Permanent contest quota exhaustion; retrying cannot help."""


class LLM:
    async def complete(self, prompt: str, system: str = "") -> str:
        raise NotImplementedError


def extract_json(text: str):
    """Достаёт JSON из ответа модели (с ```-обёрткой или лишним текстом вокруг)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (t.find("{"), t.find("[")) if i != -1]
    if not starts:
        raise LLMError("В ответе модели нет JSON")
    start = min(starts)
    end = max(t.rfind("}"), t.rfind("]"))
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Некорректный JSON от модели: {e}")


def _http(url: str, headers: dict, body: bytes | None, timeout: float, method: str = "POST", context=None) -> dict:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=context) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read(16384)
        try:
            error_code = json.loads(body).get("error", {}).get("code")
        except (ValueError, AttributeError):
            error_code = None
        cls = LLMQuotaError if error_code == "insufficient_quota" else LLMError
        raise cls(f"HTTP {e.code}: {body[:300].decode('utf-8', 'replace')}", e.code)
    except Exception as e:
        raise LLMError(str(e))


def _post_json(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    return _http(url, headers, json.dumps(payload).encode(), timeout)


class OpenAICompatLLM(LLM):
    """Любой сервис с OpenAI-совместимым /chat/completions (OpenAI, vLLM, Ollama, OpenRouter, ...)."""

    async def complete(self, prompt: str, system: str = "") -> str:
        url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {settings.llm_api_key}"}
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        payload = {"model": settings.llm_model, "messages": messages, "temperature": 0.2}
        data = await asyncio.to_thread(_post_json, url, headers, payload, request_timeout.get() or settings.llm_timeout_s)
        return data["choices"][0]["message"]["content"]


class AnthropicLLM(LLM):
    async def complete(self, prompt: str, system: str = "") -> str:
        headers = {"Content-Type": "application/json", "x-api-key": settings.llm_api_key,
                   "anthropic-version": "2023-06-01"}
        payload = {"model": settings.llm_model or "claude-sonnet-5-5", "max_tokens": 4096,
                   "system": system, "messages": [{"role": "user", "content": prompt}]}
        data = await asyncio.to_thread(_post_json, "https://api.anthropic.com/v1/messages",
                                       headers, payload, request_timeout.get() or settings.llm_timeout_s)
        return "".join(b.get("text", "") for b in data["content"])


_request_numbers = count(1)
_qwen_log = logging.getLogger("countertest.qwen")


class QwenContestLLM(OpenAICompatLLM):
    """Официальный OpenAI-compatible endpoint хак-контеста."""
    async def complete(self, prompt: str, system: str = "") -> str:
        url = "https://hack-contest.hse-hack-club.ru/v1/chat/completions"
        key = settings.team_api_key
        if not key:
            raise LLMError("Не задан TEAM_API_KEY (ключ команды)")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        payload = {"model": "Qwen/Qwen3-Coder-Next", "messages": messages, "max_tokens": 4096, "temperature": 0.2}
        request_id = next(_request_numbers)
        _qwen_log.info("Qwen #%d: отправляю запрос", request_id)
        data = await asyncio.to_thread(_post_json, url, headers, payload, request_timeout.get() or settings.llm_timeout_s)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("Qwen returned no message") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMError("Qwen returned empty message content")
        _qwen_log.info("Qwen #%d: получен ответ модели", request_id)
        return content


def make_llm() -> LLM:
    p = settings.llm_provider.lower()
    if p == "mock":
        from .mock_llm import MockLLM
        return MockLLM()
    if p == "openai":
        return OpenAICompatLLM()
    if p == "qwen":
        return QwenContestLLM()
    if p == "anthropic":
        return AnthropicLLM()
    raise LLMError(f"Неизвестный LLM_PROVIDER: {p}")
