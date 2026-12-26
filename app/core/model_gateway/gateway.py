'''Unified GFI Model Gateway facade: routing, fallback, breaker, egress, budget, and ledger.'''

from __future__ import annotations

import asyncio
import logging
from time import perf_counter

from sqlalchemy.orm import Session

from app.core.config import demo_mode_enabled, external_ai_egress_enabled
from app.core.model_gateway.circuit_breaker import CircuitBreakerRegistry
from app.core.model_gateway.ledger import (
    check_tenant_budget,
    load_tenant_policy,
    record_usage_ledger,
)
from app.core.model_gateway.pricing import estimate_cost_usd_micros
from app.core.model_gateway.providers import (
    GeminiProviderAdapter,
    OpenAICompatibleProviderAdapter,
    ProviderAdapter,
)
from app.core.model_gateway.types import (
    BudgetExceededError,
    CircuitOpenError,
    EgressBlockedError,
    EmbeddingRequest,
    EmbeddingResponse,
    GatewayRequest,
    GatewayResponse,
    ProviderRoute,
    ProviderUnavailableError,
    TenantPolicyConfig,
)

logger = logging.getLogger(__name__)


class ModelGateway:
    '''Centralized multi-tenant LLM gateway enforcing egress, budgets, breakers, and fallbacks.'''

    def __init__(
        self,
        *,
        providers: dict[str, ProviderAdapter] | None = None,
        circuit_breakers: CircuitBreakerRegistry | None = None,
    ) -> None:
        self._providers: dict[str, ProviderAdapter] = providers or {
            "gemini": GeminiProviderAdapter(),
            "openai_compatible": OpenAICompatibleProviderAdapter(),
        }
        self._breakers = circuit_breakers or CircuitBreakerRegistry()

    @property
    def circuit_breakers(self) -> CircuitBreakerRegistry:
        return self._breakers

    def _check_egress(
        self,
        *,
        db: Session | None,
        policy: TenantPolicyConfig,
        request_id: str,
        feature_name: str,
        operation_type: str,
        provider: str,
        model: str,
        commit_ledger: bool,
    ) -> None:
        if demo_mode_enabled():
            record_usage_ledger(
                db, clinic_id=policy.clinic_id, request_id=request_id,
                feature_name=feature_name, operation_type=operation_type,
                provider=provider, model=model, fallback_used=False,
                attempt_count=0, status='blocked_egress',
                error_code='demo_mode', commit=commit_ledger,
            )
            raise EgressBlockedError('External AI calls disabled in demo mode')
        if not external_ai_egress_enabled() or not policy.allow_external_egress:
            record_usage_ledger(
                db,
                clinic_id=policy.clinic_id,
                request_id=request_id,
                feature_name=feature_name,
                operation_type=operation_type,
                provider=provider,
                model=model,
                fallback_used=False,
                attempt_count=0,
                status="blocked_egress",
                error_code="egress_disabled",
                commit=commit_ledger,
            )
            raise EgressBlockedError(
                "External AI data egress is disabled; enable global and clinic policy egress before live calls."
            )

    def _check_budget(
        self,
        *,
        db: Session | None,
        policy: TenantPolicyConfig,
        request_id: str,
        feature_name: str,
        operation_type: str,
        provider: str,
        model: str,
        commit_ledger: bool,
    ) -> None:
        try:
            check_tenant_budget(db, policy)
        except BudgetExceededError:
            record_usage_ledger(
                db,
                clinic_id=policy.clinic_id,
                request_id=request_id,
                feature_name=feature_name,
                operation_type=operation_type,
                provider=provider,
                model=model,
                fallback_used=False,
                attempt_count=0,
                status="blocked_budget",
                error_code="budget_exceeded",
                commit=commit_ledger,
            )
            raise

    async def complete(
        self,
        request: GatewayRequest,
        *,
        db: Session | None = None,
        commit_ledger: bool = False,
        policy_override: TenantPolicyConfig | None = None,
    ) -> GatewayResponse:
        policy = policy_override or load_tenant_policy(db, request.clinic_id)
        routes = policy.ordered_completion_routes(
            override_provider=request.provider_override,
            override_model=request.model_override,
        )
        operation_type = "json_completion" if request.json_mode else "completion"
        primary = routes[0]

        self._check_egress(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=primary.provider,
            model=primary.model,
            commit_ledger=commit_ledger,
        )
        self._check_budget(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=primary.provider,
            model=primary.model,
            commit_ledger=commit_ledger,
        )

        timeout_s = float(request.timeout_seconds or policy.timeout_seconds)
        started = perf_counter()
        attempts = 0
        all_circuits_open = True
        last_error_code = "provider_unavailable"
        last_route = primary

        for route_idx, route in enumerate(routes):
            adapter = self._providers.get(route.provider)
            if adapter is None:
                all_circuits_open = False
                last_error_code = "unknown_provider"
                continue
            if self._breakers.is_open(request.clinic_id, route.provider, route.model):
                last_route = route
                last_error_code = "circuit_open"
                continue

            all_circuits_open = False
            last_route = route
            for _ in range(policy.max_retries + 1):
                attempts += 1
                try:
                    result = await asyncio.wait_for(
                        adapter.complete_async(
                            model=route.model,
                            contents=request.contents,
                            system_instruction=request.system_instruction,
                            json_mode=request.json_mode,
                            temperature=request.temperature,
                            max_output_tokens=request.max_output_tokens,
                            timeout_seconds=timeout_s,
                            base_url=route.base_url,
                        ),
                        timeout=timeout_s,
                    )
                    self._breakers.record_success(request.clinic_id, route.provider, route.model)
                    latency_ms = round((perf_counter() - started) * 1000)
                    cost_micros = estimate_cost_usd_micros(
                        provider=route.provider,
                        model=route.model,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                    )
                    fallback_used = route_idx > 0
                    record_usage_ledger(
                        db,
                        clinic_id=request.clinic_id,
                        request_id=request.request_id,
                        feature_name=request.feature_name,
                        operation_type=operation_type,
                        provider=route.provider,
                        model=route.model,
                        fallback_used=fallback_used,
                        attempt_count=attempts,
                        status="success",
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                        total_tokens=result.total_tokens,
                        cost_usd_micros=cost_micros,
                        latency_ms=latency_ms,
                        commit=commit_ledger,
                    )
                    return GatewayResponse(
                        text=result.text,
                        provider=route.provider,
                        model=route.model,
                        request_id=request.request_id,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                        total_tokens=result.total_tokens,
                        cost_usd_micros=cost_micros,
                        latency_ms=latency_ms,
                        fallback_used=fallback_used,
                        attempt_count=attempts,
                    )
                except Exception as exc:
                    last_error_code = type(exc).__name__
                    self._breakers.record_failure(request.clinic_id, route.provider, route.model)
                    logger.warning(
                        "ModelGateway route failed (clinic_id=%s feature=%s provider=%s error=%s)",
                        request.clinic_id,
                        request.feature_name,
                        route.provider,
                        last_error_code,
                    )
                    if self._breakers.is_open(request.clinic_id, route.provider, route.model):
                        break

        latency_ms = round((perf_counter() - started) * 1000)
        final_status = "circuit_open" if all_circuits_open else "failed"
        record_usage_ledger(
            db,
            clinic_id=request.clinic_id,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=last_route.provider,
            model=last_route.model,
            fallback_used=len(routes) > 1,
            attempt_count=attempts,
            status=final_status,
            error_code=last_error_code,
            latency_ms=latency_ms,
            commit=commit_ledger,
        )
        if all_circuits_open:
            raise CircuitOpenError("All configured model routes are temporarily circuit-open")
        raise ProviderUnavailableError(
            f"All configured model routes failed for feature '{request.feature_name}'"
        )

    def complete_sync(
        self,
        request: GatewayRequest,
        *,
        db: Session | None = None,
        commit_ledger: bool = False,
    ) -> GatewayResponse:
        policy = load_tenant_policy(db, request.clinic_id)
        routes = policy.ordered_completion_routes(
            override_provider=request.provider_override,
            override_model=request.model_override,
        )
        operation_type = "json_completion" if request.json_mode else "completion"
        primary = routes[0]

        self._check_egress(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=primary.provider,
            model=primary.model,
            commit_ledger=commit_ledger,
        )
        self._check_budget(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=primary.provider,
            model=primary.model,
            commit_ledger=commit_ledger,
        )

        timeout_s = float(request.timeout_seconds or policy.timeout_seconds)
        started = perf_counter()
        attempts = 0
        all_circuits_open = True
        last_error_code = "provider_unavailable"
        last_route = primary

        for route_idx, route in enumerate(routes):
            adapter = self._providers.get(route.provider)
            if adapter is None:
                all_circuits_open = False
                last_error_code = "unknown_provider"
                continue
            if self._breakers.is_open(request.clinic_id, route.provider, route.model):
                last_route = route
                last_error_code = "circuit_open"
                continue

            all_circuits_open = False
            last_route = route
            for _ in range(policy.max_retries + 1):
                attempts += 1
                try:
                    result = adapter.complete_sync(
                        model=route.model,
                        contents=request.contents,
                        system_instruction=request.system_instruction,
                        json_mode=request.json_mode,
                        temperature=request.temperature,
                        max_output_tokens=request.max_output_tokens,
                        timeout_seconds=timeout_s,
                        base_url=route.base_url,
                    )
                    self._breakers.record_success(request.clinic_id, route.provider, route.model)
                    latency_ms = round((perf_counter() - started) * 1000)
                    cost_micros = estimate_cost_usd_micros(
                        provider=route.provider,
                        model=route.model,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                    )
                    fallback_used = route_idx > 0
                    record_usage_ledger(
                        db,
                        clinic_id=request.clinic_id,
                        request_id=request.request_id,
                        feature_name=request.feature_name,
                        operation_type=operation_type,
                        provider=route.provider,
                        model=route.model,
                        fallback_used=fallback_used,
                        attempt_count=attempts,
                        status="success",
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                        total_tokens=result.total_tokens,
                        cost_usd_micros=cost_micros,
                        latency_ms=latency_ms,
                        commit=commit_ledger,
                    )
                    return GatewayResponse(
                        text=result.text,
                        provider=route.provider,
                        model=route.model,
                        request_id=request.request_id,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                        total_tokens=result.total_tokens,
                        cost_usd_micros=cost_micros,
                        latency_ms=latency_ms,
                        fallback_used=fallback_used,
                        attempt_count=attempts,
                    )
                except Exception as exc:
                    last_error_code = type(exc).__name__
                    self._breakers.record_failure(request.clinic_id, route.provider, route.model)
                    if self._breakers.is_open(request.clinic_id, route.provider, route.model):
                        break

        latency_ms = round((perf_counter() - started) * 1000)
        final_status = "circuit_open" if all_circuits_open else "failed"
        record_usage_ledger(
            db,
            clinic_id=request.clinic_id,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type=operation_type,
            provider=last_route.provider,
            model=last_route.model,
            fallback_used=len(routes) > 1,
            attempt_count=attempts,
            status=final_status,
            error_code=last_error_code,
            latency_ms=latency_ms,
            commit=commit_ledger,
        )
        if all_circuits_open:
            raise CircuitOpenError("All configured model routes are temporarily circuit-open")
        raise ProviderUnavailableError(
            f"All configured model routes failed for feature '{request.feature_name}'"
        )

    def embed_sync(
        self,
        request: EmbeddingRequest,
        *,
        db: Session | None = None,
        commit_ledger: bool = False,
    ) -> EmbeddingResponse:
        if not request.texts:
            return EmbeddingResponse(
                vectors=[],
                provider=request.provider_override or "gemini",
                model=request.model_override or "gemini-embedding-001",
                request_id=request.request_id,
            )

        policy = load_tenant_policy(db, request.clinic_id)
        route = ProviderRoute(
            provider=request.provider_override or policy.embedding_provider,
            model=request.model_override or policy.embedding_model,
        )
        self._check_egress(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type="embedding",
            provider=route.provider,
            model=route.model,
            commit_ledger=commit_ledger,
        )
        self._check_budget(
            db=db,
            policy=policy,
            request_id=request.request_id,
            feature_name=request.feature_name,
            operation_type="embedding",
            provider=route.provider,
            model=route.model,
            commit_ledger=commit_ledger,
        )

        adapter = self._providers.get(route.provider)
        if adapter is None:
            raise ProviderUnavailableError(f"Unknown embedding provider '{route.provider}'")
        if self._breakers.is_open(request.clinic_id, route.provider, route.model):
            raise CircuitOpenError("Embedding route is temporarily circuit-open")

        started = perf_counter()
        try:
            result = adapter.embed_sync(
                model=route.model,
                texts=request.texts,
                dimension=request.dimension,
                timeout_seconds=float(policy.timeout_seconds),
                base_url=route.base_url,
            )
            self._breakers.record_success(request.clinic_id, route.provider, route.model)
            latency_ms = round((perf_counter() - started) * 1000)
            cost_micros = estimate_cost_usd_micros(
                provider=route.provider,
                model=route.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=0,
            )
            record_usage_ledger(
                db,
                clinic_id=request.clinic_id,
                request_id=request.request_id,
                feature_name=request.feature_name,
                operation_type="embedding",
                provider=route.provider,
                model=route.model,
                fallback_used=False,
                attempt_count=1,
                status="success",
                prompt_tokens=result.prompt_tokens,
                completion_tokens=0,
                total_tokens=result.total_tokens,
                cost_usd_micros=cost_micros,
                latency_ms=latency_ms,
                commit=commit_ledger,
            )
            return EmbeddingResponse(
                vectors=result.vectors,
                provider=route.provider,
                model=route.model,
                request_id=request.request_id,
                prompt_tokens=result.prompt_tokens,
                total_tokens=result.total_tokens,
                cost_usd_micros=cost_micros,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            self._breakers.record_failure(request.clinic_id, route.provider, route.model)
            record_usage_ledger(
                db,
                clinic_id=request.clinic_id,
                request_id=request.request_id,
                feature_name=request.feature_name,
                operation_type="embedding",
                provider=route.provider,
                model=route.model,
                fallback_used=False,
                attempt_count=1,
                status="failed",
                error_code=type(exc).__name__,
                latency_ms=round((perf_counter() - started) * 1000),
                commit=commit_ledger,
            )
            raise ProviderUnavailableError(
                f"Embedding request failed for feature '{request.feature_name}'"
            ) from exc


_DEFAULT_GATEWAY: ModelGateway | None = None


def get_model_gateway() -> ModelGateway:
    global _DEFAULT_GATEWAY
    if _DEFAULT_GATEWAY is None:
        _DEFAULT_GATEWAY = ModelGateway()
    return _DEFAULT_GATEWAY
