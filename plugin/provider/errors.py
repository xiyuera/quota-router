"""Conservative provider-specific subscription-exhaustion classification."""
from __future__ import annotations

import re
from typing import Any

from . import state

_MESSAGE_KEYS = {"message", "msg", "detail", "error", "error_description"}
_CODE_KEYS = {"code", "status_code", "statuscode", "error_code", "errorcode", "biz_code", "bizcode"}
_RESET_KEYS = {"reset_at", "reset_time", "resettime", "reset_time_ms", "resettime_ms"}
_KIMI_WINDOWS = {
    "5-hour usage limit": "reset_5h",
    "weekly (7-day) usage limit": "reset_week",
    "monthly usage limit for this billing cycle": "reset_month",
}


def _normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _collect_values(value: Any, keys: set[str], output: list[Any], depth: int = 0) -> None:
    if depth > 8 or len(output) >= 64:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).strip().lower()
            if normalized in keys and not isinstance(child, (dict, list, tuple)):
                output.append(child)
            if isinstance(child, (dict, list, tuple)):
                _collect_values(child, keys, output, depth + 1)
    elif isinstance(value, (list, tuple)):
        for child in value[:32]:
            _collect_values(child, keys, output, depth + 1)


def _message(message: Any, body: Any) -> str:
    values = [message] if message else []
    if isinstance(body, str):
        values.append(body)
    else:
        _collect_values(body, _MESSAGE_KEYS, values)
    return _normalize_text(" ".join(str(value) for value in values if value is not None))


def _codes(error_code: Any, body: Any) -> set[int]:
    values = [error_code] if error_code is not None else []
    _collect_values(body, _CODE_KEYS, values)
    codes: set[int] = set()
    for value in values:
        try:
            text = str(value).strip()
            if re.fullmatch(r"[0-9]+", text):
                codes.add(int(text))
        except (ValueError, TypeError):
            pass
    return codes


def _structured_codes(error_code: Any, body: Any) -> set[str]:
    values = [error_code] if error_code is not None else []
    _collect_values(body, _CODE_KEYS, values)
    return {_normalize_text(value) for value in values}


def _body_reset(body: Any) -> float | None:
    values: list[Any] = []
    _collect_values(body, _RESET_KEYS, values)
    for value in values:
        parsed = state.parse_datetime(value)
        if parsed is not None:
            return parsed.timestamp()
    return None


def _verdict(reason: str, reset_at: float | None = None) -> dict[str, Any]:
    retryable = reason == "rate_limit"
    context: dict[str, Any] = {"quota_exhausted": True}
    if reset_at is not None:
        context["reset_at"] = reset_at
    return {
        "reason": reason,
        "retryable": retryable,
        "should_rotate_credential": False,
        "should_fallback": True,
        "error_context": context,
    }


def classify_api_error(
    provider: str,
    error: Exception,
    *,
    status_code: int | None = None,
    error_code: Any = None,
    message: str | None = None,
    body: Any = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    del error, model  # Never stringify either; they may carry sensitive request data.
    section = state.provider_state(provider)
    if provider == "kimi-coding":
        if status_code != 429:
            return None
        text = _message(message, body)
        # Explicitly reject common transient 429s even if an envelope contains
        # additional account text. They are not subscription exhaustion proof.
        if any(phrase in text for phrase in (
            "concurrent request limit", "receiving too many requests", "engine is currently overloaded"
        )):
            return None
        for phrase, reset_key in _KIMI_WINDOWS.items():
            if phrase in text:
                # state.json has no weekly Kimi window; unknown reset stays absent.
                return _verdict("rate_limit", state.reset_epoch(section, reset_key))
        if "credit balance is insufficient" in text or "extra usage balance has run out" in text or "extra usage limit set for your account" in text:
            return _verdict("billing")
        return None

    if provider == "minimax-cn":
        codes = _codes(error_code, body)
        if 2067 in codes:
            # Plan exhaustion is billing; only a reset explicitly supplied by
            # the error is safe here. A weekly cache reset is not assumed to
            # be the plan's billing-cycle reset.
            return _verdict("billing", _body_reset(body))
        if 2056 in codes:
            reset_at = _body_reset(body)
            if reset_at is None:
                reset_at = state.reset_epoch(section, "reset_5h")
            return _verdict("rate_limit", reset_at)
        # 2062 rate limit, 2064 cluster load and 2066 timeout are transient;
        # decline so Hermes' built-in classifier retains their normal semantics.
        return None

    if provider == "alibaba-token-plan-cn":
        if status_code == 429 and "insufficient_quota" in _structured_codes(error_code, body):
            return _verdict("billing", state.reset_epoch(section, "reset_month"))
        return None

    # DeepSeek's official exhaustion error contract is unverified. Even an
    # insufficient-balance-looking sample is deliberately not classified here.
    return None
