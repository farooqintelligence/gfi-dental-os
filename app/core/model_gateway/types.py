'''Typed request, response, policy, and exception contracts for GFI Model Gateway.'''

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Sequence
from uuid import uuid4

ProviderName = Literal["gemini", "openai_compatible"]


class ModelGatewayError(RuntimeError):
    '''Base exception for all Model Gateway failures.'''

    error_code: str = "gateway_error"


class EgressBlockedError(ModelGatewayError):
    error_code = "egress_blocked"


class BudgetExceededError(ModelGatewayError):
    error_code = "budget_exceeded"


class CircuitOpenError(ModelGatewayError):
    error_code = "circuit_open"


class ProviderUnavailableError(ModelGatewayError):
    error_code = "provider_unavailable"


class InvalidModelResponseError(ModelGatewayError):
    error_code = "invalid_model_response"


@dataclass(frozen=True)
class ProviderRoute:
    provider: str
    model: str
    base_url: str | None = None


@dataclass(frozen=True)
class TenantPolicyConfig:
    clinic_id: int
    primary_provider: str = "gemini"
    primary_model: str = "gemini-2.5-flash"
    embedding_provider: str = "gemini"
    embedding_model: str = "gemini-embedding-001"
    fallback_routes: tuple[ProviderRoute, ...] = ()
    allow_external_egress: bool = True
    zero_data_retention_required: bool = True
    timeout_seconds: int = 20
    max_retries: int = 1
    daily_budget_usd_micros: int = 25_000_000
    monthly_budget_usd_micros: int = 250_000_000
    daily_token_limit: int = 2_000_000

    def ordered_completion_routes(
        self,
        *,
        override_provider: str | None = None,
        override_model: str | None = None,
    ) -> list[ProviderRoute]:
        primary = ProviderRoute(
            provider=override_provider or self.primary_provider,
            model=override_model or self.primary_model,
        )
        routes = [primary]
        seen = {(primary.provider, primary.model, primary.base_url)}
        for route in self.fallback_routes:
            key = (route.provider, route.model, route.base_url)
            if key not in seen:
                seen.add(key)
                routes.append(route)
        return routes


@dataclass(frozen=True)
class GatewayRequest:
    clinic_id: int
    feature_name: str
    contents: Any
    system_instruction: str | None = None
    json_mode: bool = False
    temperature: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: float | None = None
    provider_override: str | None = None
    model_override: str | None = None
    request_id: str = field(default_factory=lambda: uuid4().hex)


@dataclass(frozen=True)
class GatewayResponse:
    text: str
    provider: str
    model: str
    request_id: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd_micros: int = 0
    latency_ms: int = 0
    fallback_used: bool = False
    attempt_count: int = 1


@dataclass(frozen=True)
class EmbeddingRequest:
    clinic_id: int
    feature_name: str
    texts: Sequence[str]
    dimension: int
    model_override: str | None = None
    provider_override: str | None = None
    request_id: str = field(default_factory=lambda: uuid4().hex)


@dataclass(frozen=True)
class EmbeddingResponse:
    vectors: list[list[float]]
    provider: str
    model: str
    request_id: str
    prompt_tokens: int = 0
    total_tokens: int = 0
    cost_usd_micros: int = 0
    latency_ms: int = 0
    fallback_used: bool = False
    attempt_count: int = 1
