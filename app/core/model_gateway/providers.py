'''Provider adapters for GFI Model Gateway (Gemini and OpenAI-compatible).'''

from __future__ import annotations

import logging
from dataclasses import dataclass
import inspect
import ipaddress
import os
from typing import Any, Protocol, Sequence
from urllib.parse import urlsplit

from app.core.model_gateway.types import InvalidModelResponseError, ProviderUnavailableError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderCompletionResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class ProviderEmbeddingResult:
    vectors: list[list[float]]
    prompt_tokens: int = 0
    total_tokens: int = 0


class ProviderAdapter(Protocol):
    name: str

    async def complete_async(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult: ...

    def complete_sync(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult: ...

    def embed_sync(
        self,
        *,
        model: str,
        texts: Sequence[str],
        dimension: int,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderEmbeddingResult: ...


def validate_provider_base_url(url: str) -> str:
    '''Enforce HTTPS except for loopback HTTP, rejecting credentials/query/fragments.'''
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        loopback = hostname == "localhost"
        if hostname:
            try:
                loopback = loopback or ipaddress.ip_address(hostname).is_loopback
            except ValueError:
                pass
    except ValueError as exc:
        raise ProviderUnavailableError(
            "Provider base URL must be a valid HTTPS URL or a loopback HTTP URL"
        ) from exc

    if (
        not hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback))
    ):
        raise ProviderUnavailableError(
            "Provider base URL must use HTTPS except for loopback development and must not contain "
            "embedded credentials, query parameters, or fragments"
        )
    return url


def _extract_gemini_usage(response: Any) -> tuple[int, int, int]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return 0, 0, 0
    prompt = int(getattr(usage, "prompt_token_count", 0) or 0)
    completion = int(getattr(usage, "candidates_token_count", 0) or 0)
    total = int(getattr(usage, "total_token_count", 0) or (prompt + completion))
    return max(0, prompt), max(0, completion), max(0, total)


class GeminiProviderAdapter:
    name = "gemini"

    def __init__(self, *, client_factory=None) -> None:
        self._client_factory = client_factory

    def _build_client(self):
        if self._client_factory is not None:
            return self._client_factory()
        from google import genai

        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured")
        return genai.Client(api_key=api_key)

    def _build_config(
        self,
        *,
        system_instruction: str | None,
        json_mode: bool,
        temperature: float | None,
        max_output_tokens: int | None,
    ):
        from google.genai import types

        kwargs: dict[str, Any] = {}
        if json_mode:
            kwargs["response_mime_type"] = "application/json"
        if system_instruction:
            kwargs["system_instruction"] = system_instruction
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens
        return types.GenerateContentConfig(**kwargs) if kwargs else None

    async def complete_async(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult:
        client = self._build_client()
        config = self._build_config(
            system_instruction=system_instruction,
            json_mode=json_mode,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        try:
            kwargs: dict[str, Any] = {"model": model, "contents": contents}
            if config is not None:
                kwargs["config"] = config
            response = await client.aio.models.generate_content(**kwargs)
            text = (getattr(response, "text", None) or "").strip()
            if not text:
                raise InvalidModelResponseError("Gemini returned an empty response")
            prompt_t, completion_t, total_t = _extract_gemini_usage(response)
            return ProviderCompletionResult(
                text=text,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                total_tokens=total_t,
            )
        finally:
            aio = getattr(client, "aio", None)
            aclose = getattr(aio, "aclose", None)
            if callable(aclose):
                try:
                    maybe = aclose()
                    if inspect.isawaitable(maybe):
                        await maybe
                except Exception as exc:
                    logger.warning(
                        "Failed to close provider client (exception_type=%s)",
                        type(exc).__name__,
                    )

    def complete_sync(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult:
        client = self._build_client()
        config = self._build_config(
            system_instruction=system_instruction,
            json_mode=json_mode,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        kwargs: dict[str, Any] = {"model": model, "contents": contents}
        if config is not None:
            kwargs["config"] = config
        response = client.models.generate_content(**kwargs)
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise InvalidModelResponseError("Gemini returned an empty response")
        prompt_t, completion_t, total_t = _extract_gemini_usage(response)
        return ProviderCompletionResult(
            text=text,
            prompt_tokens=prompt_t,
            completion_tokens=completion_t,
            total_tokens=total_t,
        )

    def embed_sync(
        self,
        *,
        model: str,
        texts: Sequence[str],
        dimension: int,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderEmbeddingResult:
        from google.genai import types

        if not texts:
            return ProviderEmbeddingResult(vectors=[])
        client = self._build_client()
        response = client.models.embed_content(
            model=model,
            contents=list(texts),
            config=types.EmbedContentConfig(output_dimensionality=dimension),
        )
        embeddings = getattr(response, "embeddings", None)
        if not embeddings or len(embeddings) != len(texts):
            raise InvalidModelResponseError("Embedding provider returned unexpected vector count")
        vectors: list[list[float]] = []
        for item in embeddings:
            values = [float(v) for v in item.values]
            if len(values) != dimension:
                raise InvalidModelResponseError(
                    f"Expected embedding dimension {dimension}, got {len(values)}"
                )
            vectors.append(values)
        est_tokens = sum(max(1, len(t.split())) for t in texts)
        return ProviderEmbeddingResult(
            vectors=vectors,
            prompt_tokens=est_tokens,
            total_tokens=est_tokens,
        )


class OpenAICompatibleProviderAdapter:
    name = "openai_compatible"

    def __init__(self, *, async_client_factory=None, sync_client_factory=None) -> None:
        self._async_client_factory = async_client_factory
        self._sync_client_factory = sync_client_factory

    def _resolve_endpoint_and_key(self, base_url: str | None) -> tuple[str, str]:
        endpoint = validate_provider_base_url(
            base_url or os.environ.get("OPENAI_API_BASE") or "http://localhost:8000/v1"
        )
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise ProviderUnavailableError("OPENAI_API_KEY is not configured")
        return endpoint, api_key

    def _build_messages(self, contents: Any, system_instruction: str | None) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        user_text = contents if isinstance(contents, str) else str(contents)
        messages.append({"role": "user", "content": user_text})
        return messages

    def _extract_usage(self, response: Any) -> tuple[int, int, int]:
        usage = getattr(response, "usage", None)
        if usage is None:
            return 0, 0, 0
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or 0)
        total = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
        return max(0, prompt), max(0, completion), max(0, total)

    async def complete_async(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult:
        if self._async_client_factory is not None:
            client = self._async_client_factory()
        else:
            from openai import AsyncOpenAI

            endpoint, api_key = self._resolve_endpoint_and_key(base_url)
            client = AsyncOpenAI(base_url=endpoint, api_key=api_key, timeout=timeout_seconds)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": self._build_messages(contents, system_instruction),
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            kwargs["max_tokens"] = max_output_tokens

        try:
            response = await client.chat.completions.create(**kwargs)
            text = (response.choices[0].message.content or "").strip()
            if not text:
                raise InvalidModelResponseError("OpenAI-compatible provider returned an empty response")
            prompt_t, completion_t, total_t = self._extract_usage(response)
            return ProviderCompletionResult(
                text=text,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                total_tokens=total_t,
            )
        finally:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                maybe = close_fn()
                if inspect.isawaitable(maybe):
                    await maybe

    def complete_sync(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        json_mode: bool = False,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderCompletionResult:
        if self._sync_client_factory is not None:
            client = self._sync_client_factory()
        else:
            from openai import OpenAI

            endpoint, api_key = self._resolve_endpoint_and_key(base_url)
            client = OpenAI(base_url=endpoint, api_key=api_key, timeout=timeout_seconds)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": self._build_messages(contents, system_instruction),
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            kwargs["max_tokens"] = max_output_tokens

        try:
            response = client.chat.completions.create(**kwargs)
            text = (response.choices[0].message.content or "").strip()
            if not text:
                raise InvalidModelResponseError("OpenAI-compatible provider returned an empty response")
            prompt_t, completion_t, total_t = self._extract_usage(response)
            return ProviderCompletionResult(
                text=text,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                total_tokens=total_t,
            )
        finally:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                close_fn()

    def embed_sync(
        self,
        *,
        model: str,
        texts: Sequence[str],
        dimension: int,
        timeout_seconds: float = 20.0,
        base_url: str | None = None,
    ) -> ProviderEmbeddingResult:
        if not texts:
            return ProviderEmbeddingResult(vectors=[])
        if self._sync_client_factory is not None:
            client = self._sync_client_factory()
        else:
            from openai import OpenAI

            endpoint, api_key = self._resolve_endpoint_and_key(base_url)
            client = OpenAI(base_url=endpoint, api_key=api_key, timeout=timeout_seconds)

        try:
            response = client.embeddings.create(model=model, input=list(texts))
            vectors = [[float(v) for v in item.embedding] for item in response.data]
            if len(vectors) != len(texts) or any(len(v) != dimension for v in vectors):
                raise InvalidModelResponseError("Embedding provider returned unexpected dimensions")
            prompt_t, _, total_t = self._extract_usage(response)
            return ProviderEmbeddingResult(
                vectors=vectors,
                prompt_tokens=prompt_t,
                total_tokens=total_t or prompt_t,
            )
        finally:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                close_fn()
