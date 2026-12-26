'''Deterministic micro-USD cost calculation for GFI Model Gateway.'''

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

_MICROS_PER_USD = Decimal("1000000")
_PER_MILLION = Decimal("1000000")

# Rates in USD per 1,000,000 tokens: (input_usd_per_1m, output_usd_per_1m)
MODEL_PRICING_PER_1M_USD: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-2.5-flash": (Decimal("0.30"), Decimal("2.50")),
    "gemini-2.5-flash-lite": (Decimal("0.10"), Decimal("0.40")),
    "gemini-2.5-pro": (Decimal("1.25"), Decimal("10.00")),
    "gemini-2.0-flash": (Decimal("0.10"), Decimal("0.40")),
    "gemini-embedding-001": (Decimal("0.15"), Decimal("0.00")),
    "text-embedding-004": (Decimal("0.15"), Decimal("0.00")),
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "gpt-4o": (Decimal("2.50"), Decimal("10.00")),
    "text-embedding-3-small": (Decimal("0.02"), Decimal("0.00")),
    "llama3": (Decimal("0.00"), Decimal("0.00")),
}

DEFAULT_FALLBACK_RATE: tuple[Decimal, Decimal] = (Decimal("0.50"), Decimal("2.00"))


def lookup_pricing(provider: str, model: str) -> tuple[Decimal, Decimal]:
    normalized = (model or "").strip().lower()
    if normalized in MODEL_PRICING_PER_1M_USD:
        return MODEL_PRICING_PER_1M_USD[normalized]
    for prefix, rate in MODEL_PRICING_PER_1M_USD.items():
        if normalized.startswith(prefix):
            return rate
    if provider == "openai_compatible" and any(
        local_tag in normalized for local_tag in ("llama", "qwen", "mistral", "deepseek", "ollama")
    ):
        return (Decimal("0.00"), Decimal("0.00"))
    return DEFAULT_FALLBACK_RATE


def estimate_cost_usd_micros(
    *,
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> int:
    '''Return integer USD micro-dollars (1 USD = 1,000,000 micros).'''
    p_tokens = max(0, int(prompt_tokens or 0))
    c_tokens = max(0, int(completion_tokens or 0))
    if p_tokens == 0 and c_tokens == 0:
        return 0
    in_rate, out_rate = lookup_pricing(provider, model)
    usd = (
        (Decimal(p_tokens) * in_rate / _PER_MILLION)
        + (Decimal(c_tokens) * out_rate / _PER_MILLION)
    )
    micros = (usd * _MICROS_PER_USD).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return max(0, int(micros))
