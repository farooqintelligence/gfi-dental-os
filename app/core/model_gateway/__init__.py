'''GFI Model Gateway: unified multi-tenant LLM routing, fallback, egress, and cost ledger.'''

from app.core.model_gateway.circuit_breaker import CircuitBreakerRegistry
from app.core.model_gateway.gateway import ModelGateway, get_model_gateway
from app.core.model_gateway.pricing import estimate_cost_usd_micros
from app.core.model_gateway.providers import (
    GeminiProviderAdapter,
    OpenAICompatibleProviderAdapter,
    ProviderAdapter,
    validate_provider_base_url,
)
from app.core.model_gateway.types import (
    BudgetExceededError,
    CircuitOpenError,
    EgressBlockedError,
    EmbeddingRequest,
    EmbeddingResponse,
    GatewayRequest,
    GatewayResponse,
    InvalidModelResponseError,
    ModelGatewayError,
    ProviderRoute,
    ProviderUnavailableError,
    TenantPolicyConfig,
)

__all__ = [
    "BudgetExceededError",
    "CircuitBreakerRegistry",
    "CircuitOpenError",
    "EgressBlockedError",
    "EmbeddingRequest",
    "EmbeddingResponse",
    "GatewayRequest",
    "GatewayResponse",
    "GeminiProviderAdapter",
    "InvalidModelResponseError",
    "ModelGateway",
    "ModelGatewayError",
    "OpenAICompatibleProviderAdapter",
    "ProviderAdapter",
    "ProviderRoute",
    "ProviderUnavailableError",
    "TenantPolicyConfig",
    "estimate_cost_usd_micros",
    "get_model_gateway",
    "validate_provider_base_url",
]
