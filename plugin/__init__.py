"""Quota Router cost center: tools, /cost and `hermes cost-center`.

The companion `provider/` package owns the four model-provider hooks. This
outer standalone package owns every user-facing cost-center surface.
"""
from __future__ import annotations

from hermes_sdk import CliArgument, CliContext, CliResult, CommandContext, Plugin, ToolCall

from . import quota_router_cost_core as core

plugin = Plugin()


def _location(services) -> tuple[str, object]:
    return services.profile, services.profile_home


def _overview_result(services) -> dict:
    profile, home = _location(services)
    return core.overview(home=home, profile=profile)


def _spend_result(services, days: int) -> dict:
    profile, home = _location(services)
    return core.spend(days=days, home=home, profile=profile)


@plugin.tool(summary="四家额度、首选与候选总览", emoji="📊")
def cost_center_overview(call: ToolCall) -> str:
    """查看 Kimi、MiniMax、百炼和 DeepSeek 的成本中心总览。

    不接收参数，不调用厂商接口。返回四家各窗口已用/剩余百分比、重置时刻、
    near_limit、疑似用满标记、Kimi credits、DeepSeek CNY 余额，以及按订阅剩余
    额度动态计算的首选和下一候选。plan_exhausted 只是预测，不代表请求被拒。
    """
    try:
        return core.format_overview(_overview_result(call.services))
    except Exception as exc:
        return f"成本中心总览读取失败：{type(exc).__name__}: {exc}"


@plugin.tool(summary="订阅用量与真实现金支出摘要", emoji="💰")
def cost_center_spend(call: ToolCall, days: int = 7) -> str:
    """查看最近 N 天用量与成本，并附四家额度余量。

    Args:
        days: 回看天数，整数 1..3650，默认 7。日桶按 session 开始日归属，
              不是逐 API 调用流水。返回订阅内 token/请求、Hermes estimated
              与 actual 分栏，以及 DeepSeek 余额差值的 CNY 真实现金口径。
              订阅用量美元等价值是估算，不是订阅账单。只读本地缓存和数据库。
    """
    try:
        if isinstance(days, bool) or not 1 <= days <= 3650:
            return "days 必须是 1..3650 的整数"
        overview = _overview_result(call.services)
        spend = _spend_result(call.services, days)
        return core.format_cost_summary(overview, spend)
    except Exception as exc:
        return f"成本中心用量读取失败：{type(exc).__name__}: {exc}"


def _slash_days(raw_args: str) -> int | None:
    text = raw_args.strip().lower()
    if not text or text == "week":
        return 7
    if text == "today":
        return 1
    try:
        days = int(text)
    except ValueError:
        return None
    return days if 1 <= days <= 3650 else None


@plugin.command("cost", description="四家额度与成本摘要", args_hint="[天数|today|week]", argument_mode="text")
def cost(ctx: CommandContext, raw_args: str) -> str:
    days = _slash_days(raw_args)
    if days is None:
        return "用法：/cost [天数|today|week]，例如 /cost 7；天数范围 1..3650。"
    try:
        return core.format_cost_summary(_overview_result(ctx.services), _spend_result(ctx.services, days))
    except Exception as exc:
        return f"/cost 读取失败：{type(exc).__name__}: {exc}"


def _json_requested(args) -> bool:
    return args.get("output") == "json"


def _failure(surface: str, exc: Exception, json_output: bool) -> CliResult:
    message = f"{surface} 读取失败：{type(exc).__name__}: {exc}"
    if json_output:
        return CliResult(core.json_text({"ok": False, "errors": [message]}), 1)
    return CliResult(message + "\n", 1)


_OUTPUT = CliArgument("--output", help="输出格式", choices=("text", "json"), default="text")
_DAYS = CliArgument("--days", help="回看天数（1..3650）", kind=int, default=7)


@plugin.cli_command("cost-center overview", description="四家额度、首选与候选", arguments=(_OUTPUT,))
def cost_center_overview_cli(ctx: CliContext, args) -> CliResult:
    try:
        data = _overview_result(ctx.services)
        return CliResult(core.json_text(data) if _json_requested(args) else core.format_overview(data) + "\n", 0)
    except Exception as exc:
        return _failure("cost-center overview", exc, _json_requested(args))


@plugin.cli_command("cost-center spend", description="按会话归属日统计用量与现金支出", arguments=(_DAYS, _OUTPUT))
def cost_center_spend_cli(ctx: CliContext, args) -> CliResult:
    try:
        days = args.get("days", 7)
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 3650:
            raise ValueError("days 必须是 1..3650 的整数")
        data = _spend_result(ctx.services, days)
        return CliResult(core.json_text(data) if _json_requested(args) else core.format_spend(data) + "\n", 0)
    except Exception as exc:
        return _failure("cost-center spend", exc, _json_requested(args))


@plugin.cli_command("cost-center health", description="采集器新鲜度与只读数据库状态", arguments=(_OUTPUT,))
def cost_center_health_cli(ctx: CliContext, args) -> CliResult:
    try:
        profile, home = _location(ctx.services)
        data = core.health(home=home, profile=profile)
        # Health is diagnostic data, so an unhealthy collector still has a
        # parseable result and exit 0; malformed invocation/runtime failure is 1.
        return CliResult(core.json_text(data) if _json_requested(args) else core.format_health(data) + "\n", 0)
    except Exception as exc:
        return _failure("cost-center health", exc, _json_requested(args))

# --- main session capability routing (decision-model direct choice, zero introspection) ---
try:
    from . import main_session_router as _main_session_router
    _main_session_router.register_on(plugin)
except Exception:
    import logging as _logging
    _logging.getLogger("quota_router").warning("main_session_router registration failed", exc_info=True)
