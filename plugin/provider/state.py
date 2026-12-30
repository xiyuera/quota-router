"""Fault-tolerant, standard-library-only access to the collector's state.json."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

MAX_STATE_BYTES = 1_048_576


def read_state(path: Path | None = None) -> dict[str, Any] | None:
    path = path or config.state_path()
    try:
        if not path.is_file() or path.stat().st_size > MAX_STATE_BYTES:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, TypeError, UnicodeError):
        return None


def provider_state(provider: str, state: dict[str, Any] | None = None) -> dict[str, Any] | None:
    state = read_state() if state is None else state
    key = config.PROVIDER_STATE_KEYS.get(provider)
    if not key or not isinstance(state, dict):
        return None
    section = state.get(key)
    return section if isinstance(section, dict) else None


def finite_number(value: Any, *, minimum: float | None = None, maximum: float | None = None) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(str(value).strip())
    except (ValueError, TypeError):
        return None
    if not math.isfinite(number):
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def percent(value: Any) -> float | None:
    """Parse the collector's unified 0..100 percentage schema.

    Since 2026-12-28 20:01 every used_* value is already a percentage. Raw API
    ratios, where applicable, live in separate used_*_raw fields and must never
    be scaled here.
    """
    number = finite_number(value, minimum=0.0, maximum=100.0)
    return number


def parse_datetime(value: Any) -> datetime | None:
    """Return only aware datetimes; accept ISO strings and epoch seconds/ms."""
    try:
        if isinstance(value, datetime):
            result = value
        elif isinstance(value, bool) or value is None:
            return None
        elif isinstance(value, (int, float)):
            number = float(value)
            if not math.isfinite(number):
                return None
            result = datetime.fromtimestamp(number / 1000.0 if abs(number) > 1e11 else number, timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                result = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                number = float(text)
                result = datetime.fromtimestamp(number / 1000.0 if abs(number) > 1e11 else number, timezone.utc)
        else:
            return None
        if result.tzinfo is None or result.utcoffset() is None:
            return None
        return result
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def snapshot_fetched_at(state: dict[str, Any], path: Path | None = None) -> datetime | None:
    parsed = parse_datetime(state.get("updated_at"))
    if parsed is not None:
        return parsed
    try:
        return datetime.fromtimestamp((path or config.state_path()).stat().st_mtime, timezone.utc)
    except (OSError, ValueError, OverflowError):
        return None


def reset_epoch(section: dict[str, Any] | None, key: str) -> float | None:
    if not section:
        return None
    parsed = parse_datetime(section.get(key))
    return parsed.timestamp() if parsed is not None else None
