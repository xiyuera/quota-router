"""Subscription-aware USD cost estimates from static CNY price snapshots."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from . import config, state

CST = timezone(timedelta(hours=8), name="Asia/Shanghai")
ZERO = Decimal(0)
MILLION = Decimal(1_000_000)
FX = Decimal(str(config.CNY_PER_USD))


def _now() -> datetime:
    return datetime.now(CST)


def normalize_model(model: str) -> str:
    name = str(model or "").strip().lower()
    return name.rsplit("/", 1)[-1] if name else ""


def is_deepseek_peak(when: datetime) -> bool:
    if when.tzinfo is None:
        when = when.replace(tzinfo=CST)
    local = when.astimezone(CST)
    if local.weekday() >= 5:
        return False
    minutes = local.hour * 60 + local.minute
    return 9 * 60 <= minutes < 12 * 60 or 14 * 60 <= minutes < 18 * 60


def _token_count(usage: Any, field: str) -> int | None:
    value = getattr(usage, field, 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _included(provider: str) -> CostResult:
    # Lazy import avoids a discovery cycle: usage_pricing can trigger provider
    # discovery while it is itself still initializing.
    from agent.usage_pricing import CostResult

    return CostResult(
        amount_usd=ZERO, status="included", source="none", label="included",
        pricing_version=config.PRICING_VERSION,
        notes=(f"{provider}: subscription cache has valid percent windows; no per-call invoice; "
               "plan_exhausted is predictive and does not prove rejection or overage",),
    )


def _valid_subscription_sample(provider: str, section: dict[str, Any]) -> bool:
    # Since the 2026-12-28 schema change, plan_exhausted only means an observed
    # window ratio >=100%. Real calls can still return HTTP 200, so it must not
    # turn an included subscription call into a fictional post-plan charge.
    if section.get("used_unit") != "percent":
        return False
    required = {
        "kimi-coding": ("used_5h", "used_month"),
        "minimax-cn": ("used_5h", "used_week"),
        "alibaba-token-plan-cn": ("used_month",),
    }[provider]
    return all(state.finite_number(section.get(key), minimum=0.0) is not None for key in required)


def _calculate(model: str, usage: Any, price: config.CNYPrice, source_url: str, period: str) -> CostResult | None:
    from agent.usage_pricing import CostResult

    counts = {key: _token_count(usage, key) for key in (
        "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"
    )}
    if any(value is None for value in counts.values()):
        return None
    components = {
        "input": (counts["input_tokens"], price.input),
        "output": (counts["output_tokens"], price.output),
        "cache_read": (counts["cache_read_tokens"], price.cache_read),
        "cache_write": (counts["cache_write_tokens"], price.cache_write),
    }
    # An unpriced, actually used component makes the whole estimate unreliable.
    if any(tokens > 0 and unit_price is None for tokens, unit_price in components.values()):
        return None
    try:
        breakdown_cny = {
            key: Decimal(tokens) * Decimal(str(unit_price or 0.0)) / MILLION
            for key, (tokens, unit_price) in components.items()
        }
        amount_usd = sum(breakdown_cny.values(), ZERO) / FX
        breakdown_usd = tuple((key, value / FX) for key, value in breakdown_cny.items())
    except (InvalidOperation, ValueError, OverflowError):
        return None
    return CostResult(
        amount_usd=amount_usd, status="estimated", source="official_docs_snapshot",
        label=f"estimated ({period})", pricing_version=config.PRICING_VERSION,
        notes=(f"CNY list-price estimate; USD uses provisional 1 USD = {config.CNY_PER_USD} CNY", source_url),
        breakdown=breakdown_usd,
    )


def get_usage_cost(provider: str, model: str, usage: Any) -> CostResult | None:
    name = normalize_model(model)
    if provider == "deepseek":
        peak = is_deepseek_peak(_now())
        table = config.DEEPSEEK_PEAK_PRICES if peak else config.DEEPSEEK_OFF_PEAK_PRICES
        price = table.get(name)
        if price is None:
            return None
        return _calculate(model, usage, price, config.DEEPSEEK_PRICE_SOURCE, "peak" if peak else "off-peak")

    if provider not in {"kimi-coding", "minimax-cn", "alibaba-token-plan-cn"}:
        return None
    section = state.provider_state(provider)
    if section is None:
        return None
    if _valid_subscription_sample(provider, section):
        return _included(provider)
    return None
