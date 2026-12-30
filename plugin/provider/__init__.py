"""Cached quota/cost/exhaustion hooks for four existing Hermes providers.

Only refresh_credential can perform network I/O, and only for Bailian when
explicitly invoked. Import and all request-path hooks use local data only.
"""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

try:
    # Private Hermes v1.1.2 helpers are needed to preserve built-in reasoning
    # behavior exactly. Upgrade drift must never prevent provider registration.
    from agent.reasoning_effort import (
        DEEPSEEK_V4_EFFORTS,
        DEEPSEEK_V4_OVERRIDES,
        KIMI_K3_EFFORTS,
        KIMI_K3_OVERRIDES,
        dashscope_preserve_thinking_extras,
        thinking_toggle_extras,
    )
    _REASONING_HELPERS_AVAILABLE = True
except ImportError:
    DEEPSEEK_V4_EFFORTS = DEEPSEEK_V4_OVERRIDES = None
    KIMI_K3_EFFORTS = KIMI_K3_OVERRIDES = None
    dashscope_preserve_thinking_extras = thinking_toggle_extras = None
    _REASONING_HELPERS_AVAILABLE = False

from hermes_cli.version_info import hermes_user_agent
from hermes_sdk.providers import ProviderProfile
from providers import register_provider
from providers.base import OMIT_TEMPERATURE, LazyHeaders

from . import credentials, errors, pricing, switch_events, usage

log = logging.getLogger("quota_router")
TARGETS = ("kimi-coding", "minimax-cn", "alibaba-token-plan-cn", "deepseek")


def _classifier(provider: str):
    def classify_api_error(
        error: Exception,
        *,
        status_code: int | None = None,
        error_code: Any = None,
        message: str | None = None,
        body: Any = None,
        model: str | None = None,
    ) -> dict[str, Any] | None:
        try:
            verdict = errors.classify_api_error(
                provider, error, status_code=status_code, error_code=error_code,
                message=message, body=body, model=model,
            )
        except Exception as exc:
            # Never leak body/message/error text into logs or break classification.
            log.debug("quota-router classifier declined provider=%s exception=%s", provider, type(exc).__name__)
            return None
        log.debug(
            "quota-router hook=classify_api_error provider=%s status=%s classified=%s",
            provider, status_code, verdict.get("reason") if verdict else None,
        )
        # 换家事件持久化：核心 _fallback_trigger 只存内存且用完即清，这里由插件补记。
        # 只记与额度/限流/欠费相关的判定，note 用人话摘要（不放原始 body），写失败绝不影响返回值。
        try:
            if verdict and switch_events.is_quota_related(verdict.get("reason")):
                reason_label = "限流/额度窗口" if verdict.get("reason") == "rate_limit" else "计费/额度不足"
                summary = f"分类命中{reason_label}（HTTP {status_code}），判定 should_fallback={bool(verdict.get('should_fallback'))}"
                if message:
                    summary += f"；摘要：{message}"
                switch_events.record_switch_event(
                    provider=provider,
                    model=model,
                    reason=verdict.get("reason"),
                    http_status=status_code,
                    quota_related=True,
                    will_fallback=verdict.get("should_fallback"),
                    note=summary,
                )
        except Exception as exc:
            log.debug("quota-router switch event hook skipped exc=%s", type(exc).__name__)
        return verdict

    return classify_api_error


def _refresher(provider: str):
    def refresh_credential(entry: Any) -> dict[str, Any] | None:
        # Do not repr(entry): a pooled row contains access/refresh tokens.
        if provider != "alibaba-token-plan-cn":
            return None
        log.debug("quota-router hook=refresh_credential provider=%s", provider)
        # Failures deliberately propagate: a refresh must never fake success.
        return credentials.refresh_bailian_credential(entry)

    return refresh_credential


def _hook_fields(provider: str) -> dict[str, Any]:
    # These are dataclass instance fields, not ordinary override-only methods.
    return {
        "classify_api_error": _classifier(provider),
        "refresh_credential": _refresher(provider),
    }


class QuotaProfile(ProviderProfile):
    def fetch_account_usage(
        self, *, base_url: str | None = None, api_key: str | None = None
    ):
        del base_url, api_key  # Cached state is not keyed by or logged with secrets.
        try:
            snapshot = usage.fetch_account_usage(self.name)
        except Exception as exc:
            log.debug("quota-router usage unavailable provider=%s exception=%s", self.name, type(exc).__name__)
            return None
        log.debug(
            "quota-router hook=fetch_account_usage provider=%s available=%s",
            self.name, snapshot is not None,
        )
        return snapshot

    def get_usage_cost(self, model: str, usage_value: Any):
        try:
            result = pricing.get_usage_cost(self.name, model, usage_value)
        except Exception as exc:
            log.debug("quota-router pricing declined provider=%s exception=%s", self.name, type(exc).__name__)
            return None
        log.debug(
            "quota-router hook=get_usage_cost provider=%s model=%s status=%s",
            self.name, model, getattr(result, "status", None),
        )
        return result


KIMI_CODE_BASE_URL = "https://api.kimi.com/coding"
_KIMI_HEADERS = {
    "HTTP-Referer": "https://hermes-agent.nousresearch.com",
    "X-Title": "Hermes Agent",
    "User-Agent": lambda: hermes_user_agent("HermesAgent"),
    "Accept-Encoding": "gzip",
}


def _is_confirmed_kimi_coding_url(base_url: str) -> bool:
    try:
        parsed = urlparse(base_url)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and (parsed.hostname or "").lower() == "api.kimi.com"
        and port in (None, 443)
        and parsed.username is None
        and parsed.password is None
        and parsed.path.rstrip("/") in {"/coding", "/coding/v1"}
        and not parsed.query
        and not parsed.fragment
    )


class KimiProfile(QuotaProfile):
    def runtime_base_url(self, *, api_key: str, default: str, env_url: str) -> str:
        if env_url:
            return env_url
        if api_key and api_key.startswith("sk-kimi-"):
            return KIMI_CODE_BASE_URL
        return default

    def fetch_models(self, *, api_key=None, base_url=None, timeout=8.0):
        effective_base = (base_url or self.base_url or "").rstrip("/")
        confirmed = _is_confirmed_kimi_coding_url(effective_base)
        if confirmed and urlparse(effective_base).path.rstrip("/") == "/coding":
            effective_base += "/v1"
        models = super().fetch_models(api_key=api_key, base_url=effective_base or None, timeout=timeout)
        if models is None or confirmed:
            return models
        return [model for model in models if model.strip().lower() != "k3"]

    def build_api_kwargs_extras(self, *, reasoning_config=None, model=None, **context):
        if not _REASONING_HELPERS_AVAILABLE:
            return {}, {}
        extra_body, top_level = thinking_toggle_extras(
            reasoning_config, KIMI_K3_EFFORTS, KIMI_K3_OVERRIDES
        )
        thinking = extra_body.get("thinking")
        if isinstance(thinking, dict) and thinking.get("type") == "enabled" and "k2" in (model or "").lower():
            extra_body["thinking"] = {**thinking, "keep": "all"}
        return extra_body, top_level


class MiniMaxProfile(QuotaProfile):
    def build_api_kwargs_extras(
        self, *, reasoning_config=None, model=None, base_url=None, **context
    ):
        parsed = urlparse(str(base_url or "").strip())
        global_openai = (
            (parsed.hostname or "").lower() == "api.minimax.io"
            and parsed.path.rstrip("/").lower() == "/v1"
        )
        name = str(model or "").strip().lower().removeprefix("minimax/")
        if not global_openai or name not in {"minimax-m3", "minimax-m4", "minimax-m3.1-flash"}:
            return {}, {}
        extra_body = {"reasoning_split": True}
        if name == "minimax-m3" and isinstance(reasoning_config, dict) and reasoning_config.get("enabled") is False:
            extra_body["thinking"] = {"type": "disabled"}
        elif reasoning_config is not None:
            extra_body["thinking"] = {"type": "adaptive"}
        return extra_body, {}


class DashScopeProfile(QuotaProfile):
    def build_api_kwargs_extras(self, *, model=None, **context):
        if not _REASONING_HELPERS_AVAILABLE:
            return {}, {}
        return dashscope_preserve_thinking_extras(model), {}


class DeepSeekProfile(QuotaProfile):
    def build_api_kwargs_extras(self, *, reasoning_config=None, model=None, **context):
        if not _REASONING_HELPERS_AVAILABLE:
            return {}, {}
        name = (model or "").strip().lower()
        versioned_v4_plus = name.startswith("deepseek-v") and not name.startswith("deepseek-v3")
        if not versioned_v4_plus and name != "deepseek-flash":
            return {}, {}
        extras, top_level = thinking_toggle_extras(
            reasoning_config, DEEPSEEK_V4_EFFORTS, DEEPSEEK_V4_OVERRIDES, always_emit_toggle=True
        )
        effort = (reasoning_config.get("effort") or "").strip().lower() if isinstance(reasoning_config, dict) else ""
        if reasoning_config is not None and effort in {"none", "false", "disabled"}:
            return {"thinking": {"type": "disabled"}}, {}
        return extras, top_level


kimi = KimiProfile(
    name="kimi-coding",
    aliases=("kimi", "moonshot", "kimi-for-coding"),
    env_vars=("KIMI_API_KEY", "KIMI_CODING_API_KEY"),
    base_url="https://api.moonshot.ai/v1",
    fixed_temperature=OMIT_TEMPERATURE,
    default_max_tokens=32000,
    default_headers=LazyHeaders(_KIMI_HEADERS),
    default_aux_model="kimi-k2-turbo-preview",
    **_hook_fields("kimi-coding"),
)

minimax_cn = MiniMaxProfile(
    name="minimax-cn",
    aliases=("minimax-china", "minimax_cn"),
    api_mode="anthropic_messages",
    env_vars=("MINIMAX_CN_API_KEY",),
    base_url="https://api.minimaxi.com/anthropic",
    auth_type="api_key",
    default_aux_model="MiniMax-M3",
    **_hook_fields("minimax-cn"),
)

alibaba_token_plan_cn = DashScopeProfile(
    name="alibaba-token-plan-cn",
    aliases=("dashscope-token-plan-cn",),
    display_name="Alibaba Cloud (Token Plan, China)",
    description="Alibaba Cloud Model Studio Token Plan, mainland-China endpoint",
    signup_url="https://help.aliyun.com/zh/model-studio/",
    env_vars=("ALIBABA_TOKEN_PLAN_CN_API_KEY", "ALIBABA_TOKEN_PLAN_API_KEY", "ALIBABA_TOKEN_PLAN_CN_BASE_URL"),
    base_url="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    auth_type="api_key",
    **_hook_fields("alibaba-token-plan-cn"),
)

deepseek = DeepSeekProfile(
    name="deepseek",
    aliases=("deepseek-chat", "deep-seek"),
    env_vars=("DEEPSEEK_API_KEY",),
    display_name="DeepSeek",
    description="DeepSeek — native DeepSeek API",
    signup_url="https://platform.deepseek.com/",
    fallback_models=("deepseek-v4-pro", "deepseek-flash"),
    base_url="https://api.deepseek.com/v1",
    default_aux_model="deepseek-flash",
    unsupported_response_formats=("json_schema",),
    **_hook_fields("deepseek"),
)

for profile in (kimi, minimax_cn, alibaba_token_plan_cn, deepseek):
    register_provider(profile)
