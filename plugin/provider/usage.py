"""Translate cached collector data into native Hermes account-usage snapshots."""
from __future__ import annotations

from typing import Any

from . import config, state


def fetch_account_usage(provider: str) -> AccountUsageSnapshot | None:
    # Lazy import avoids the analogous account_usage/provider-discovery cycle.
    from agent.account_usage import AccountUsageSnapshot, AccountUsageWindow

    path = config.state_path()
    document = state.read_state(path)
    section = state.provider_state(provider, document)
    fetched_at = state.snapshot_fetched_at(document, path) if document and section else None
    if not section or fetched_at is None:
        return None
    try:
        if provider != "deepseek" and section.get("used_unit") != "percent":
            # Fail closed instead of guessing whether a small value is a ratio.
            return None
        if provider == "kimi-coding":
            used_5h = state.percent(section.get("used_5h"))
            used_month = state.percent(section.get("used_month"))
            if used_5h is None or used_month is None:
                return None
            windows = (
                AccountUsageWindow("5-hour", used_5h, state.parse_datetime(section.get("reset_5h"))),
                AccountUsageWindow("Monthly total", used_month, state.parse_datetime(section.get("reset_month"))),
            )
            return AccountUsageSnapshot(
                provider=provider, source="kimi_coding_usages", fetched_at=fetched_at,
                title="Kimi Code", plan="Kimi Code", windows=windows, usage_window=True,
            )
        if provider == "minimax-cn":
            used_5h = state.percent(section.get("used_5h"))
            used_week = state.percent(section.get("used_week"))
            if used_5h is None or used_week is None:
                return None
            windows = (
                AccountUsageWindow("Current interval", used_5h, state.parse_datetime(section.get("reset_5h")), scope="model"),
                AccountUsageWindow("Weekly", used_week, state.parse_datetime(section.get("reset_week")), scope="model"),
            )
            return AccountUsageSnapshot(
                provider=provider, source="minimax_token_plan", fetched_at=fetched_at,
                title="MiniMax M Plan", plan="M Plan", windows=windows, usage_window=True,
                details=("Collector samples model_remains[0]; windows are model-scoped.",),
            )
        if provider == "alibaba-token-plan-cn":
            used_month = state.percent(section.get("used_month"))
            if used_month is None:
                return None
            return AccountUsageSnapshot(
                provider=provider, source="bailian_console_quota", fetched_at=fetched_at,
                title="Alibaba Cloud Token Plan", plan="Token Plan",
                windows=(AccountUsageWindow(
                    "Plan quota", used_month, state.parse_datetime(section.get("reset_month"))
                ),),
                usage_window=True,
            )
        if provider == "deepseek":
            balance = state.finite_number(section.get("balance_cny"), minimum=0.0)
            usable = section.get("balance_usable")
            if balance is None or not isinstance(usable, bool):
                return None
            details = [f"Balance: {balance:.2f} CNY; available: {str(usable).lower()}"]
            today = state.finite_number(section.get("today_cny"), minimum=0.0)
            if today is not None:
                day = section.get("day") if isinstance(section.get("day"), str) else "current collector day"
                details.append(f"Balance-decrease spend for {day}: {today:.4f} CNY")
            details.append("Balance is not a resettable usage window; no used percentage is inferred.")
            return AccountUsageSnapshot(
                provider=provider, source="deepseek_balance", fetched_at=fetched_at,
                title="DeepSeek", plan="Pay as you go", windows=(), details=tuple(details),
            )
    except (TypeError, ValueError, OverflowError):
        return None
    return None
