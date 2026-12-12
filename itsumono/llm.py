"""LLM clients: Nebius (default), Microsoft Foundry (fallback) and a scripted Fake for tests."""

from __future__ import annotations

import base64
import json
import math
import os
from typing import Protocol

import openai


class LLMError(Exception):
    """Any provider failure. Messages carry the model and a short reason, never a key."""


class LLM(Protocol):
    def vision_json(self, model: str, image_jpeg: bytes, system: str, user: str, schema: dict, timeout_s: float) -> dict: ...
    def chat_json(self, model: str, system: str, user: str, schema: dict, timeout_s: float) -> dict: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def _reason(exc: Exception) -> str:
    """Short, key-free reason: exception class and HTTP status only."""
    status = getattr(exc, "status_code", None)
    return f"{type(exc).__name__}" + (f" HTTP {status}" if status else "")


def _check(model: str, data: object, schema: dict) -> dict:
    if not isinstance(data, dict):
        raise LLMError(f"{model}: JSON is not an object")
    missing = [k for k in (schema or {}).get("required", []) if k not in data]
    if missing:
        raise LLMError(f"{model}: missing keys {missing}")
    return data


class _OpenAICompatLLM:
    """Shared chat/vision JSON logic over an OpenAI-compatible client."""

    _client = None

    def _extra_params(self, model: str = "") -> dict:
        """Per-provider request params (e.g. temperature)."""
        return {}

    def _model_for(self, model: str) -> str:
        return model

    def _complete(self, model: str, system: str, user_content, schema: dict, timeout_s: float) -> dict:
        if self._client is None:
            raise LLMError(f"{model}: provider not configured (missing key)")
        wire_model = self._model_for(model)

        def call(response_format: dict, sys_text: str) -> str:
            resp = self._client.chat.completions.create(
                model=wire_model,
                messages=[{"role": "system", "content": sys_text}, {"role": "user", "content": user_content}],
                response_format=response_format,
                timeout=timeout_s,
                **self._extra_params(wire_model),
            )
            return resp.choices[0].message.content

        try:
            try:
                text = call({"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}, system)
            except openai.BadRequestError:
                fallback = f"{system}\n\nReply with JSON only matching this JSON schema:\n{json.dumps(schema, ensure_ascii=False)}"
                text = call({"type": "json_object"}, fallback)
        except LLMError:
            raise
        except Exception as exc:  # timeouts, HTTP errors, SDK errors
            raise LLMError(f"{model}: {_reason(exc)}") from None
        if not isinstance(text, str) or not text.strip():
            raise LLMError(f"{model}: empty response")
        t = text.strip()
        if t.startswith("```"):
            t = t.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(t)
        except ValueError:
            raise LLMError(f"{model}: response is not valid JSON") from None
        return _check(model, data, schema)

    def chat_json(self, model: str, system: str, user: str, schema: dict, timeout_s: float) -> dict:
        return self._complete(model, system, user, schema, timeout_s)

    def vision_json(self, model: str, image_jpeg: bytes, system: str, user: str, schema: dict, timeout_s: float) -> dict:
        url = "data:image/jpeg;base64," + base64.b64encode(image_jpeg).decode("ascii")
        content = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": url}}]
        return self._complete(model, system, content, schema, timeout_s)


class NebiusLLM(_OpenAICompatLLM):
    # Vision readers that think before answering spend 6-15k hidden tokens on dense pages (26-34 s); with thinking off
    # they answer in 3-8 s and read the same lines (measured on 123 test documents). Only the listed models change.
    NO_THINK = {m.strip() for m in os.getenv("NO_THINK_MODELS", "nvidia/Nemotron-3.5-Super-VL").split(",") if m.strip()}

    def _extra_params(self, model: str = "") -> dict:
        p: dict = {"temperature": 0}
        if model in self.NO_THINK:
            p["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        return p

    def __init__(self, settings):
        self._embed_model = settings.embed_model
        self._client = (
            openai.OpenAI(base_url=settings.nebius_base_url, api_key=settings.nebius_api_key, max_retries=0)
            if settings.nebius_api_key
            else None
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._client is None:
            raise LLMError(f"{self._embed_model}: provider not configured (missing key)")
        try:
            resp = self._client.embeddings.create(model=self._embed_model, input=texts, timeout=30)
            return [list(d.embedding) for d in resp.data]
        except Exception as exc:
            raise LLMError(f"{self._embed_model}: {_reason(exc)}") from None


class FoundryLLM(_OpenAICompatLLM):
    """Azure-OpenAI-compatible fallback. Always calls the configured deployment."""

    def __init__(self, settings):
        self._deployment = settings.foundry_deployment
        self._client = (
            openai.OpenAI(
                base_url=f"{settings.foundry_endpoint.rstrip('/')}/openai/v1/",
                api_key=settings.foundry_key,
                max_retries=0,
            )
            if settings.foundry_endpoint and settings.foundry_key
            else None
        )

    # No temperature: GPT-5-family reasoning deployments reject non-default values.
    def _model_for(self, model: str) -> str:
        return self._deployment

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("FoundryLLM does not provide embeddings")


def _char_vector(text: str, dim: int = 64) -> list[float]:
    v = [0.0] * dim
    for ch in text:
        v[ord(ch) % dim] += 1.0
    return v


class FakeLLM:
    def __init__(self, script: dict[str, list] | None = None, embed_fn=None):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.embed_fn = embed_fn
        self.calls: list[tuple[str, str]] = []

    def _pop(self, model: str, kind: str):
        self.calls.append((kind, model))
        queue = self.script.get(model)
        if not queue:
            return None
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def chat_json(self, model, system, user, schema, timeout_s) -> dict:
        item = self._pop(model, "chat")
        return {} if item is None else item

    def vision_json(self, model, image_jpeg, system, user, schema, timeout_s) -> dict:
        item = self._pop(model, "vision")
        if item is None:
            raise LLMError("unscripted")
        return item

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.embed_fn:
            return self.embed_fn(texts)
        return [_char_vector(t) for t in texts]


def make_llm(settings) -> LLM:
    if settings.llm == "nebius":
        return NebiusLLM(settings)
    if settings.llm == "foundry":
        return FoundryLLM(settings)
    if settings.llm == "fake":
        return FakeLLM()
    raise LLMError(f"unknown ITSUMONO_LLM {settings.llm!r}")
