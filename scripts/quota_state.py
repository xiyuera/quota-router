#!/usr/bin/env python3
"""quota-probe v2 — 采集四家额度并产出路由用的 state.json。

采集：
  Kimi Code  GET https://api.kimi.com/coding/v1/usages
              → 5h/月度 used_ratio、reset、加油包余额
  MiniMax    GET https://api.minimaxi.com/backend/account/token_plan/remains_percent
              → 5h/周 used_percent、窗口结束时间
  百炼       bl usage token-plan --output json（凭据复制到私有临时目录后调用，避开属主校验）
              → 月度已用百分比、reset
  DeepSeek   GET https://api.deepseek.com/user/balance
              → 余额、当日已花 ¥（**按余额差值累计**，token 口径只作参考量）

输出：
  /opt/share/ops/quota-router/state.json  ← 路由代理读它做优先级判断
  /opt/data/cache/quota-probe/last.json  ← 回执（保留旧 cron 契约）
  stdout：仅在状态变化时输出（no_agent cron：正常静默）
"""
import json
import os
import pathlib
import shutil
import sqlite3
import sys
import subprocess
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SH_TZ = ZoneInfo("Asia/Shanghai")
CST = timezone(timedelta(hours=8))
TZ_NAME = "Asia/Shanghai"
def _default_home() -> str:
    for key in ("QUOTA_ROUTER_HOME", "HERMES_HOME"):
        v = os.environ.get(key)
        if v:
            return os.path.expanduser(v)
    return "/opt/data" if os.path.isdir("/opt/data") else os.path.expanduser("~/.hermes")


DB_PATH = os.environ.get("QUOTA_ROUTER_DB_PATH") or os.path.join(_default_home(), "state.db")
ENV_PATH = os.path.join(_default_home(), ".env")
STATE_PATH = pathlib.Path("/opt/share/ops/quota-router/state.json")
RECEIPT = pathlib.Path("/opt/data/cache/quota-probe/last.json")
BL_CONFIG_DIR = "/opt/data/credentials/bailian"
DS_DAILY_LIMIT_CNY = 50.0
EXHAUSTED = 0.99


def load_env() -> dict:
    out = {}
    try:
        for ln in pathlib.Path(ENV_PATH).read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


ENV = load_env()


def get_json(url: str, key: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def pct(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().rstrip("%")
    try:
        return float(s)
    except ValueError:
        return None


def pct100(v):
    """归一为百分比 (0..100)。

    各家口径不同：**数字**（Kimi used_ratio=0.92、百炼 used_month_ratio=0.0000168）是 0..1 的比例；
    **带 % 的字符串**（MiniMax "84%"）已经是百分数。
    按「类型」而不是「大小」判定，避免把 "1%" 误当成 1.0 再乘 100。
    """
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip().rstrip("%")
        try:
            return float(s)
        except ValueError:
            return None
    try:
        p = float(v)
    except (TypeError, ValueError):
        return None
    return p * 100.0 if 0.0 <= p <= 1.0 else p


def ms_to_iso(v):
    try:
        return datetime.fromtimestamp(int(v) / 1000, CST).isoformat(timespec="seconds")
    except Exception:
        return None


def price_in_cents_to_cny(price_in_cents):
    """把接口 priceInCents（单位：人民币「分」，字符串或整数）换算成「元」（CNY，除以 100）。

    缺失语义：None 或不可解析值返回 None（写 JSON 即 null）；真实的 "0" 是有效金额，返回 0.0。
    绝不把缺失的 None 当成 0。
    """
    if price_in_cents is None or isinstance(price_in_cents, bool):
        return None
    try:
        cents = int(str(price_in_cents).strip())
    except (TypeError, ValueError):
        return None
    return round(cents / 100.0, 2)


def num_or_none(v):
    """数值化：拿不到/非数值/布尔返回 None（null），真实 0 保留 0（绝不用 0 顶替缺失）。"""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return int(f) if f.is_integer() else f


def _sub(obj, key):
    """安全取子 dict 的字段：父对象不是 dict 时返回 None。"""
    return obj.get(key) if isinstance(obj, dict) else None


MINIMAX_CREDITS_CONSOLE_URL = "https://platform.minimax.cn/console/plan"


def minimax_credits_meta() -> dict:
    """MiniMax 积分最终结论：官方接口拿不到，诚实标 available=False（不写任何积分数字，也不拿 0 顶替）。"""
    return {
        "credits_available": False,
        "credits_note": (
            "官方接口不返回 M Plan 积分：官方文档明确 remains_percent 不含积分，"
            "/v1/admin/balance 也不包含 M Plan 套餐额度与积分，且 Admin API 目前处于 Beta 定向开放阶段；"
            "只能在 MiniMax 控制台查看（拿到接口值前保持不可用，不做任何转录或猜测）。"
        ),
        "credits_console_url": MINIMAX_CREDITS_CONSOLE_URL,
    }


def _extract_json_with(text: str, key: str):
    """从可能含多个 JSON 文档的输出里取出含 key 的那个（bl 的 JSON 是 pretty-print 多行）。"""
    text = text or ""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and key in obj:
            return obj
    except Exception:
        pass
    dec = json.JSONDecoder()
    idx = 0
    while True:
        start = text.find("{", idx)
        if start < 0:
            return None
        try:
            obj, end = dec.raw_decode(text[start:])
        except Exception:
            idx = start + 1
            continue
        if isinstance(obj, dict) and key in obj:
            return obj
        idx = start + end


def probe_kimi() -> dict:
    key = ENV.get("KIMI_API_KEY")
    if not key:
        return {"ok": False, "state": "UNKNOWN", "note": "无 KIMI_API_KEY"}
    try:
        d = get_json("https://api.kimi.com/coding/v1/usages", key)
    except Exception as e:
        return {"ok": False, "state": "UNKNOWN", "note": f"请求失败 {str(e)[:80]}"}
    u = d.get("usages") or {}
    h5 = u.get("limit_5h") or {}
    mo = u.get("limit_month_total") or {}
    r5_raw, rm_raw = pct(h5.get("used_ratio")), pct(mo.get("used_ratio"))
    r5, rm = pct100(h5.get("used_ratio")), pct100(mo.get("used_ratio"))
    # 比例到 100% 只说明「这个窗口用满了」，**不等于被拒**（2026-12-28 实测：Kimi 月度 100% 时真实调用仍 200）。
    # 真正被拒的信号是错误（429 + 额度文案），由插件的 classify_api_error 判定并按 reset 冷藏。
    exhausted = bool((r5 is not None and r5 >= 100.0) or (rm is not None and rm >= 100.0))
    near = bool((r5 is not None and r5 >= 95.0) or (rm is not None and rm >= 95.0))
    booster = d.get("booster_wallet") or {}
    wallet = booster.get("balance") or {}
    auto_charge = price_in_cents_to_cny(_sub(_sub(booster, "autoRefillCharge"), "priceInCents"))
    auto_threshold = price_in_cents_to_cny(_sub(_sub(booster, "autoRefillThreshold"), "priceInCents"))
    if auto_charge is None and auto_threshold is None:
        auto_refill_enabled = None  # 两项都拿不到 → null，不猜成 False
    else:
        auto_refill_enabled = bool((auto_charge or 0.0) > 0 or (auto_threshold or 0.0) > 0)
    def _money_cny(key):
        # priceInCents 单位是「分」，统一经显式函数除以 100 换成「元」；缺失 → None（null）
        return price_in_cents_to_cny(_sub(_sub(booster, key), "priceInCents"))
    return {
        "ok": True,
        "state": "FAIL" if exhausted else ("WARN" if near else "OK"),
        "lines": [f"Kimi 月度已用 {(rm or 0):.1f}%，5h 已用 {(r5 or 0):.1f}%"],
        "route": {"plan_exhausted": exhausted, "near_limit": near,
                  "used_unit": "percent",
                  "used_5h": r5, "used_month": rm,
                  "used_5h_raw": r5_raw, "used_month_raw": rm_raw,
                  "reset_5h": h5.get("reset_time"), "reset_month": mo.get("reset_time"),
                  "credits_left_raw": wallet.get("amountLeft"),
                  "credits_total_raw": wallet.get("amount"),
                  # Booster 加油包钱口径（单位 CNY 元）：combined = 充值本金 + 赠送金。
                  "combined_left_cny": _money_cny("combinedMoneyLeft"),
                  "combined_total_cny": _money_cny("combinedMoneyTotal"),
                  "grant_left_cny": _money_cny("grantMoneyLeft"),
                  "grant_total_cny": _money_cny("grantMoneyTotal"),
                  "topup_limit_cny": _money_cny("topupLimit"),
                  "monthly_charge_limit_cny": _money_cny("monthlyChargeLimit"),
                  "monthly_used_cny": _money_cny("monthlyUsed"),
                  "monthly_charge_limit_enabled": booster.get("monthlyChargeLimitEnabled") if isinstance(booster.get("monthlyChargeLimitEnabled"), bool) else None,
                  "auto_refill_enabled": auto_refill_enabled,
                  "token_amount_left": num_or_none(wallet.get("amountLeft")),
                  "token_amount_total": num_or_none(wallet.get("amount")),
                  "token_amount_unit": wallet.get("unit"),
                  "status": booster.get("status"),
                  "period_start": wallet.get("periodStart"),
                  "period_end": wallet.get("periodEnd")},
    }


def probe_minimax() -> dict:
    key = ENV.get("MINIMAX_CN_API_KEY")
    if not key:
        return {"ok": False, "state": "UNKNOWN", "note": "无 MINIMAX_CN_API_KEY"}
    try:
        d = get_json("https://api.minimaxi.com/backend/account/token_plan/remains_percent", key)
    except Exception as e:
        return {"ok": False, "state": "UNKNOWN", "note": f"请求失败 {str(e)[:80]}"}
    mr = (d.get("model_remains") or [{}])[0]
    u5_raw, uw_raw = pct(mr.get("current_interval_used_percent")), pct(mr.get("current_weekly_used_percent"))
    u5, uw = pct100(mr.get("current_interval_used_percent")), pct100(mr.get("current_weekly_used_percent"))
    exhausted = bool((u5 is not None and u5 >= 100.0) or (uw is not None and uw >= 100.0))
    near = bool((u5 is not None and u5 >= 95.0) or (uw is not None and uw >= 95.0))
    return {
        "ok": True,
        "state": "FAIL" if exhausted else ("WARN" if near else "OK"),
        "lines": [f"MiniMax 5h 已用 {u5}%，周已用 {uw}%"],
        "route": {"plan_exhausted": exhausted, "near_limit": near,
                  "used_unit": "percent",
                  "used_5h": u5, "used_week": uw,
                  "used_5h_raw": u5_raw, "used_week_raw": uw_raw,
                  "reset_5h": ms_to_iso(mr.get("end_time")), "reset_week": ms_to_iso(mr.get("weekly_end_time"))},
    }


CREDITS_BASELINE = pathlib.Path("/opt/share/ops/quota-router/state/bailian_credits_baseline.json")


def _bailian_total_baseline(prev_route: dict):
    """取一个「接口实测过的套餐总额」基准：优先上一拍，其次历史基线文件。

    为什么要单独存基线：纯 HTTP 路径偶发失败会降级到 bl CLI（只给比例），若上一拍本身也是降级
    产物（total=None），credits 绝对值就彻底没了。总额在一个额度周期内是稳定值，值得单独留痕。
    """
    if prev_route.get("total_credits"):
        return prev_route.get("total_credits"), "prev_run"
    try:
        doc = json.loads(CREDITS_BASELINE.read_text())
        total = doc.get("total_credits")
        if isinstance(total, (int, float)) and total > 0:
            return total, f"baseline@{doc.get('as_of', '?')}"
    except Exception:
        pass
    return None, "none"


def _bailian_save_baseline(total) -> None:
    """接口直读到总额时写基线（原子写；写失败不影响采集）。"""
    if not (isinstance(total, (int, float)) and total > 0):
        return
    try:
        CREDITS_BASELINE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CREDITS_BASELINE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"total_credits": total,
                                   "as_of": datetime.now(CST).isoformat(timespec="seconds")},
                                  ensure_ascii=False))
        os.replace(tmp, CREDITS_BASELINE)
    except Exception:
        pass


def _bailian_derived_credits(prev_route: dict, p_raw) -> dict:
    """bl CLI 降级时按「同池」关系折算 credits：本拍实时比例 × 套餐总额（接口实测基准）。

    纪律：总额不写死常量（不写 45000 这种魔数）；基准来源只有两种——上一拍接口值、或历史基线文件；
    两者都没有就给 None，不填 0。折算值必须标 credits_basis="derived_from_ratio" 并写明基准来源，
    让界面能说清“这是折算的，不是接口直读的绝对值”。
    """
    total, origin = _bailian_total_baseline(prev_route if isinstance(prev_route, dict) else {})
    usable_total = num_or_none(total)
    usable_total = usable_total if (usable_total is not None and usable_total > 0) else None
    if usable_total is None or p_raw is None:
        return {"used_credits": None, "total_credits": usable_total,
                "credits_basis": "unavailable",
                "credits_pool_note": "credits 与月度额度是同一个池；本次降级 bl CLI 且没有接口实测的总额基准"
                                     "（上一拍与历史基线都缺），无法给出 credits 绝对值"}
    used = min(max(round(usable_total * float(p_raw), 6), 0.0), usable_total)
    return {"used_credits": used, "total_credits": usable_total,
            "credits_basis": "derived_from_ratio", "credits_total_origin": origin,
            "credits_pool_note": "credits 与月度额度是同一个池；本次降级 bl CLI 未返回绝对值，"
                                 f"此处为「当前月度占比 × 接口实测套餐总额」的折算值（总额来源：{origin}）"}


def probe_bailian(prev_route=None) -> dict:
    """百炼 Token Plan 额度：优先纯 HTTP（bailian_quota.py），**重试 3 次仍失败**才退到 bl CLI。

    为什么重试：HTTP 路径单次约 0.3s。偶发失败若直接降级 bl CLI，会把本来能拿到的 credits
    绝对值丢成 None（bl CLI 只返回比例），造成卡片上的 credits 读数“时有时无”。
    prev_route：上一拍的 route 字典（含上次接口观测到的 total_credits），供降级时按同池折算。
    """
    prev_route = prev_route if isinstance(prev_route, dict) else {}
    try:
        sys.path.insert(0, "/opt/share/ops/quota-router")
        import time as _time
        from bailian_quota import get_quota
        q = {}
        for attempt in range(3):
            q = get_quota() or {}
            if q.get("ok"):
                break
            _time.sleep(1.5 * (attempt + 1))
        if q.get("ok"):
            ratio_raw = float(q.get("used_month_ratio") or 0)
            ratio = pct100(ratio_raw)
            _bailian_save_baseline(q.get("total_credits"))  # 直读到就留一份总额基线，供后续降级折算
            exhausted = bool(ratio is not None and ratio >= 100.0)
            near = bool(ratio is not None and ratio >= 95.0)
            return {
                "ok": True,
                "state": "FAIL" if exhausted else ("WARN" if near else "OK"),
                "lines": [f"百炼 Token Plan 月度已用 {ratio:.4f}%"],
                "route": {"plan_exhausted": exhausted, "near_limit": near,
                          "used_unit": "percent",
                          "used_month": ratio, "used_month_raw": ratio_raw,
                          "reset_month": q.get("reset_time"), "source": q.get("source"),
                          # credits 与 Token Plan 月度额度是同一个池，不是 plan 之外的额外积分：
                          # 实测 used_credits/total_credits（如 1707.61/45000=3.79%）与 used_month_ratio 吻合。
                          "used_credits": num_or_none(q.get("used_credits")),
                          "total_credits": num_or_none(q.get("total_credits")),
                          "credits_basis": "api",
                          "credits_pool_note": "credits 与月度额度是同一个池（不是 plan 之外的额外积分）；来源为接口直读"},
            }
        note = q.get("note") or "未知错误"
    except Exception as e:
        note = f"纯 HTTP 路径异常 {str(e)[:80]}"
    # 兜底：bl CLI（需要 Console 登录态）
    src = pathlib.Path(BL_CONFIG_DIR)
    if not (src / "config.json").exists():
        return {"ok": False, "state": "UNKNOWN", "note": f"缺少 {src}/config.json（{note}）"}
    tmpdir = pathlib.Path(tempfile.mkdtemp(prefix="bl-"))
    try:
        shutil.copytree(src / "oauth", tmpdir / "oauth") if (src / "oauth").exists() else None
        shutil.copy2(src / "config.json", tmpdir / "config.json")
        os.chmod(tmpdir, 0o700)
        for p in tmpdir.rglob("*"):
            if p.is_file():
                os.chmod(p, 0o600)
        env = dict(os.environ)
        env["BAILIAN_CONFIG_DIR"] = str(tmpdir)
        env["PATH"] = "/opt/data/.local/bin:" + env.get("PATH", "")
        p = subprocess.run(["bl", "usage", "token-plan", "--output", "json"],
                           capture_output=True, text=True, timeout=60, env=env)
        obj = _extract_json_with(p.stdout, "per1MonthPercentage")
        if not obj or "per1MonthPercentage" not in obj:
            return {"ok": False, "state": "UNKNOWN",
                    "note": f"bl 未返回额度（{note}）"}
        p_ = pct100(obj.get("per1MonthPercentage"))
        p_raw = pct(obj.get("per1MonthPercentage"))
        return {
            "ok": True,
            "state": "FAIL" if (p_ is not None and p_ >= 100.0) else ("WARN" if (p_ is not None and p_ >= 95.0) else "OK"),
            "lines": [f"百炼 Token Plan 月度已用 {p_:.4f}%"],
            "route": {"plan_exhausted": bool(p_ is not None and p_ >= 100.0),
                      "near_limit": bool(p_ is not None and p_ >= 95.0),
                      "used_unit": "percent",
                      "used_month": p_, "used_month_raw": p_raw,
                      "reset_month": ms_to_iso(obj.get("per1MonthResetTime")), "source": "bl-cli",
                      **_bailian_derived_credits(prev_route, p_raw)},
        }
    except Exception as e:
        return {"ok": False, "state": "UNKNOWN", "note": f"bl 调用失败 {str(e)[:60]}（{note}）"}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def deepseek_token_volume() -> dict:
    """今天的 DeepSeek 用量，**按官方日报口径**（session 开始于今日）。

    `session_model_usage` 是 session×model×provider 的**累计行**，用 last_seen 过滤会把
    「今天仍在活动的会话」的历史 token 全算进来（实测虚高 17 倍）。官方日报用
    `sessions.started_at`，这里对齐。token 口径仅作参考，不用于限额判定。
    """
    out = {"basis": "session_started_today"}
    try:
        c = sqlite3.connect("file:/opt/data/state.db?mode=ro", uri=True)
    except Exception:
        return out
    day_start = datetime.now(CST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    try:
        row = c.execute(
            "select sum(u.api_call_count), sum(u.input_tokens), sum(u.cache_read_tokens), "
            "sum(u.output_tokens) from session_model_usage u "
            "join sessions s on s.id = u.session_id "
            "where u.billing_provider='deepseek' and s.started_at >= ?",
            (day_start,)).fetchone()
    except Exception:
        return out
    out.update({"calls": row[0] or 0, "input": row[1] or 0,
                "cache_read": row[2] or 0, "output": row[3] or 0})
    return out


DS_HISTORY = pathlib.Path("/opt/share/ops/quota-router/deepseek_balance_history.json")
DS_HISTORY_DAYS = 30
# DeepSeek 官方 deepseek-flash 价目（¥/M tokens）：闲时(半价) / 峰价(工作日 9-12、14-18，节假日除外见文档)
DS_PRICE = {"offpeak": (1.0, 4.0, 0.02), "peak": (2.0, 8.0, 0.04)}
DS_PEAK_DAYS = [1, 2, 3, 4, 5]  # 周一=1 ... 周五=5（ISO weekday）
DS_PEAK_HOURS = [[9, 12], [14, 18]]
TARIFF_PROOF_RETRIEVED_AT = "2026-12-29T12:14:36+08:00"

DS_PRICING_URL = "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/"
BAILIAN_PRICING_URL = "https://help.aliyun.com/zh/model-studio/model-pricing"
KIMI_PRICING_URL = "https://platform.kimi.com/docs/pricing/chat"
MINIMAX_PRICING_URL = "https://platform.minimax.cn/docs/pricing/overview"

# 百炼 Night Plan 夜间错峰折扣（2026-12-29 查官方活动页）。
# 关键：这不是 model-pricing 页能看到的——那页顶部写着「本文仅展示模型调用原价，
# 请前往百炼控制台查看活动优惠」，只读该页会得出「百炼无时段价」的错误结论。
NIGHT_PLAN_URL = "https://www.aliyun.com/benefit/client/nightplan"
# 单一权威来源：官方《Token Plan 个人版订阅与权益》页「支持的模型 → 重要」栏，
# 与活动页 benefit/client/nightplan 表述一致（两处都只点名 qwen3.8-max / qwen3.8-flash）。
TOKEN_PLAN_OVERVIEW_URL = "https://help.aliyun.com/zh/model-studio/token-plan-personal-overview"
TOKEN_PLAN_QUOTA_URL = "https://help.aliyun.com/zh/model-studio/token-plan-usage-quota"
NIGHT_PLAN_RETRIEVED_AT = "2026-12-29T13:52:00+08:00"
BL_NIGHT_MULTIPLIER = 0.4            # 官方：夜间 4 折（省 60%）
BL_NIGHT_HOURS = [[22, 24], [0, 8]]  # 北京时间 22:00 → 次日 08:00，每天（不分工作日）
BL_IDLE_MULTIPLIER = 0.5             # 官方：Token Plan 内 deepseek 型号空闲时段 5 折

# 百炼（Token Plan）时段折扣程序表：折扣只作用于点名型号，逐程序披露依据原文。
# idle 程序与 DeepSeek 官方峰谷定义同源：高峰 = 周一至周五 9-12、14-18，其余（含周末/节假日全天）为空闲。
BL_DISCOUNT_PROGRAMS = {
    "night": {
        "label": "夜间 4 折",
        "multiplier": BL_NIGHT_MULTIPLIER,
        "days": [1, 2, 3, 4, 5, 6, 7],
        "hours": [list(x) for x in BL_NIGHT_HOURS],
        # 折扣窗=夜间；非折扣窗=白天
        "models": ("qwen3.8-max", "qwen3.8-flash"),
        "window_names": ("night", "day"),
        "switch_words": ("进入夜间 4 折", "恢复原价"),
        "quote": "限时夜间折扣：每晚 22:00 - 次日 08:00 调用 qwen3.8-max、qwen3.8-flash 享 4 折。",
    },
    "idle": {
        "label": "空闲时段 5 折",
        "multiplier": BL_IDLE_MULTIPLIER,
        "days": list(DS_PEAK_DAYS),        # 高峰只在工作日；周末全天落在空闲窗
        "hours": [list(x) for x in DS_PEAK_HOURS],
        "models": ("deepseek-v4-pro-0813", "deepseek-v4-flash-0731",
                   "deepseek-v4.1-flash-1214", "deepseek-v4.1-flash-1017", "deepseek-v4.1-flash"),
        "window_names": ("idle", "peak"),
        "switch_words": ("进入空闲 5 折", "恢复原价"),
        "quote": ("限时空闲时段折扣：UTC+8 周一至周五 9:00–12:00、14:00–18:00 为高峰时段，其余时段为空闲时段，"
                  "周末（含调休补班的周末）及中国法定节假日全天为空闲时段；调用 deepseek-v4-pro-0813、"
                  "deepseek-v4-flash-0731、deepseek-v4.1-flash-1214、deepseek-v4.1-flash-1017、"
                  "deepseek-v4.1-flash 享 5 折。"),
    },
}
WINDOW_LABELS = {"night": "夜间", "day": "白天", "idle": "空闲", "peak": "峰时"}

# 在购但官方名单未列入的型号 → 一律原价。2026-12-29 用户明确指示「以百炼官方发布的为准」。
# 此前把 qwen4-max 记为「用户确认在活动内」是错的（官方两处页面均未点名它），已按官方收回。
BL_NO_DISCOUNT_MODELS = {
    "qwen4-max": "官方夜间/空闲折扣名单均未点名 qwen4-max，按原价计",
    "qwen4-35b-a3b": "官方夜间/空闲折扣名单均未点名 qwen4-35b-a3b，按原价计",
    "qwen3.7-max": "官方折扣名单未点名，按原价计",
    "qwen3.7-plus": "官方折扣名单未点名，按原价计",
    "qwen3.6-flash": "官方折扣名单未点名，按原价计",
    "auto": "平台自动路由型号，官方折扣名单未点名，按原价计",
    "decision-model": "官方说明「调用消耗 Credits」，但未公布其时段折扣，按原价计",
}

# 逐型号官方刊例价（¥/M tokens，华北2 北京）；缺项表示未核实，绝不用邻近型号凑数。
BL_MODEL_PRICES = {
    "qwen4-35b-a3b": (0.4, 2.4, 0.02),
    "qwen3.8-flash": (0.8, 2.7, 0.1),
    "qwen4-max": (10.0, 30.0, 1.0),
}

# 各卡代表模型（用于 effective_unit 的 30 天缓存命中率归属）与官方按量刊例价（¥/M tokens）。
# 注意：三家订阅卡现金口径是套餐费/额度抵扣，这里 prices 仅作公开按量刊例参考价，不代表订阅内现金扣费。
TARIFF_MODEL_SPEC = {
    "deepseek": {
        "model": "deepseek-flash",
        # 刊例（峰时原价）；当前窗口单价由 multiplier 实时折算
        "list": (2.0, 8.0, 0.04),
        "price_url": DS_PRICING_URL,
        "price_note": "deepseek-flash 官方峰时原价：入 2 元、出 8 元、缓存命中 0.04 元/M（谷时全部半价）",
    },
    "kimi": {
        "model": "k3.2-flash",
        "list": (2.0, 8.0, 0.04),
        "price_url": KIMI_PRICING_URL,
        "price_note": "Kimi 开放平台 kimi-k3.2-flash 按量刊例价：入 2、出 8、缓存命中 0.04 元/M（官方另列缓存写入费；Kimi Code 订阅不按此现金结算，仅作等价参考）",
    },
    "minimax": {
        "model": "MiniMax-M3.1-Flash",
        "list": (1.0, 4.0, 0.10),
        "price_url": MINIMAX_PRICING_URL,
        "price_note": "MiniMax 开放平台 MiniMax-M3.1-Flash 按量刊例价：入 1、出 4、缓存读取 0.1 元/M（M Plan 订阅按额度抵扣，刊例仅作参考）",
    },
    "bailian": {
        # 代表型号 = 当前实际在用的默认型号（config.yaml model.default + 9 个 profile 默认），
        # 不是账号里最贵的那档；qwen4-max 价仍保留在 BL_MODEL_PRICES 里供分型号核对。
        "model": "qwen4-35b-a3b",
        "list": BL_MODEL_PRICES["qwen4-35b-a3b"],
        "price_url": BAILIAN_PRICING_URL,
        "price_note": ("百炼 qwen4-35b-a3b 华北2（北京）刊例价：入 0.4、出 2.4、缓存命中 0.02 元/M"
                       "（官方模型卡；显式缓存创建 5m=0.5、1h=0.8 元）。分型号刊例另见 "
                       "qwen3.8-flash 入 0.8/出 2.7/缓存 0.1、qwen4-max 入 10/出 30/缓存 1.0"
                       "（Token Plan 订阅按 Credits 抵扣，不按此直接扣现金）"),
    },
}
# 额外关注的模型，用于顶层 model_cache_30d 披露分模型命中率（含 qwen4-35b-a3b）
EXTRA_CACHE_MODELS = ["qwen4-max", "qwen4-35b-a3b", "deepseek-flash", "k3.2-flash"]


def _to_sh(when: datetime | None = None) -> datetime:
    """统一到 Asia/Shanghai。naive 输入按既有约定视为 Asia/Shanghai，绝不用系统本地时区猜。"""
    if when is None:
        return datetime.now(SH_TZ)
    if when.tzinfo is None:
        return when.replace(tzinfo=SH_TZ)
    return when.astimezone(SH_TZ)


def _is_ds_peak_local(local: datetime) -> bool:
    if local.weekday() not in (0, 1, 2, 3, 4):
        return False
    mins = local.hour * 60 + local.minute
    return (9 * 60 <= mins < 12 * 60) or (14 * 60 <= mins < 18 * 60)


def is_deepseek_peak(when: datetime) -> bool:
    """DeepSeek 峰价时段：周一至周五 9-12、14-18（Asia/Shanghai；UTC 等带时区入参先换算再判）。"""
    return _is_ds_peak_local(_to_sh(when))


def ds_next_switch_at(when: datetime | None = None) -> datetime:
    """下一个峰/谷切换边界时刻（Asia/Shanghai，严格晚于 when）。

    峰段边界每天为 09:00（谷→峰）、12:00（峰→谷）、14:00（谷→峰）、18:00（峰→谷），
    仅 ISO weekday ∈ {1..5} 生效；周末整天处于谷段，下一个边界是下周一 09:00。
    """
    local = _to_sh(when)
    for offset in range(0, 16):
        day = (local + timedelta(days=offset)).date()
        # 该日候选边界（用当天 0 点构造避免跨日时分计算误差）
        midnight = datetime(day.year, day.month, day.day, tzinfo=SH_TZ)
        weekday_iso = day.isoweekday()
        for h in (9, 12, 14, 18):
            candidate = midnight.replace(hour=h)
            if weekday_iso in DS_PEAK_DAYS and candidate > local:
                # 边界只有落在「谷→峰 / 峰→谷」且确实改变状态时才有效（1-5 内 9/12/14/18 均改变状态）
                if is_deepseek_peak(candidate) != is_deepseek_peak(candidate - timedelta(seconds=1)):
                    return candidate
    # 理论上不可达（最迟下周一 09:00），兜底 raise 而不是编一个时间
    raise RuntimeError("unable to compute next DeepSeek switch boundary")


def _bl_programs_view() -> dict:
    """折扣程序的对外披露结构（界面/审计用，不含推断）。"""
    out = {}
    for key, p in BL_DISCOUNT_PROGRAMS.items():
        out[key] = {"label": p["label"], "multiplier": p["multiplier"], "models": list(p["models"]),
                    "days": list(p["days"]), "hours": [list(h) for h in p["hours"]],
                    "quote": p["quote"], "source": TOKEN_PLAN_OVERVIEW_URL}
    return out


def _bl_window_state(program_key: str, local: datetime) -> tuple[bool, datetime]:
    """返回 (当前是否处于该折扣窗口, 下一个窗口边界)。边界只到次日，绝不编造。"""
    prog = BL_DISCOUNT_PROGRAMS[program_key]
    on_name = prog["window_names"][0]

    def in_window(dt: datetime) -> bool:
        if program_key == "night":
            return _is_bl_night_local(dt)
        # idle：高峰（工作日 9-12、14-18）之外即空闲；与 DeepSeek 官方峰谷定义同源
        return not _is_ds_peak_local(dt)

    for step in range(1, 24 * 60 + 2):
        cand = local + timedelta(minutes=step)
        if in_window(cand) != in_window(cand - timedelta(minutes=1)):
            return in_window(local), cand.replace(second=0, microsecond=0)
    return in_window(local), (local + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)


def _is_bl_night_local(local: datetime) -> bool:
    """Night Plan 窗口：北京时间 22:00 → 次日 08:00，每天（不区分工作日/节假日）。"""
    return local.hour >= 22 or local.hour < 8


def bl_next_switch_at(when: datetime | None = None) -> datetime:
    """下一个夜间窗口边界（进入 22:00 或退出 08:00），返回带 Asia/Shanghai 的 datetime。"""
    local = _to_sh(when)
    for step in range(1, 24 * 60 + 2):
        candidate = local + timedelta(minutes=step)
        if _is_bl_night_local(candidate) != _is_bl_night_local(candidate - timedelta(minutes=1)):
            return candidate.replace(second=0, microsecond=0)
    return local.replace(hour=22, minute=0, second=0, microsecond=0) + timedelta(days=1)


def build_tariff(provider_key: str, now: datetime | None = None) -> dict:
    """统一 tariff 结构；kind=flat 的厂商无时段价，multiplier=1.0，next_switch_at=None。"""
    retrieved = TARIFF_PROOF_RETRIEVED_AT
    if provider_key == "deepseek":
        local = _to_sh(now)
        peak = _is_ds_peak_local(local)
        window = "peak" if peak else "off"
        mult = 1.0 if peak else 0.5
        base_in, base_out, base_cache = TARIFF_MODEL_SPEC["deepseek"]["list"]
        cur_in, cur_out, cur_cache = round(base_in * mult, 6), round(base_out * mult, 6), round(base_cache * mult, 6)
        return {
            "kind": "time_of_use",
            "tz": TZ_NAME,
            "windows": [
                {"name": "peak", "days": list(DS_PEAK_DAYS), "hours": [list(x) for x in DS_PEAK_HOURS], "multiplier": 1.0},
            ],
            "now": {
                "window": window,
                "multiplier": mult,
                "next_switch_at": ds_next_switch_at(local).isoformat(timespec="seconds"),
            },
            # prices = 当前时段生效单价；另附 base_prices（峰时刊例原价）便于核对
            "prices": {"in_cny_per_m": cur_in, "out_cny_per_m": cur_out, "cache_hit_cny_per_m": cur_cache},
            "base_prices": {"in_cny_per_m": base_in, "out_cny_per_m": base_out, "cache_hit_cny_per_m": base_cache},
            "proof": {
                "url": DS_PRICING_URL,
                "retrieved_at": retrieved,
                "quote": "空闲时段价格为高峰时段价格的一半。北京时间周一至周五（不含中国法定节假日）9:00 - 12:00、14:00 - 18:00 为高峰时段；其余时段，包括周末及中国法定节假日全天均为空闲时段。",
                "price_quote": "deepseek-flash：百万tokens输入（缓存命中）空闲 0.02 元/高峰 0.04 元；输入（缓存未命中）空闲 1 元/高峰 2 元；输出空闲 4 元/高峰 8 元。",
                "note": "官方规则排除中国法定节假日；本简化 windows 仅编码周一至周五，未内置节假日表（节假日白天会保守按峰价显示，详见文档）。",
            },
        }
    if provider_key == "bailian":
        """百炼时段折扣按「在用型号命中哪个折扣程序」判定，并把显示文案在这里一次算清。

        界面不得自己拼「切峰/切谷」字样——那会把夜间折扣说成 DeepSeek 谷时（已犯过的错）。
        """
        local = _to_sh(now)
        rep_model = TARIFF_MODEL_SPEC["bailian"]["model"]
        base_in, base_out, base_cache = BL_MODEL_PRICES.get(rep_model) or TARIFF_MODEL_SPEC["bailian"]["list"]
        prog_key = next((k for k, p in BL_DISCOUNT_PROGRAMS.items() if rep_model in p["models"]), None)
        programs = _bl_programs_view()
        if prog_key is None:
            # 在用型号不在任何官方折扣名单 → 不参与时段折扣，但绝不写「无时段价」（套餐内其他型号有）。
            return {
                "kind": "flat",
                "tz": TZ_NAME,
                "windows": [],
                "now": {"window": None, "multiplier": 1.0, "next_switch_at": None,
                        "model": rep_model, "label": None, "next_word": None,
                        "reason": BL_NO_DISCOUNT_MODELS.get(
                            rep_model, f"{rep_model} 不在官方折扣名单，按原价计")},
                "prices": {"in_cny_per_m": base_in, "out_cny_per_m": base_out, "cache_hit_cny_per_m": base_cache},
                "base_prices": {"in_cny_per_m": base_in, "out_cny_per_m": base_out,
                                "cache_hit_cny_per_m": base_cache},
                "model_prices": {m: {"in_cny_per_m": v[0], "out_cny_per_m": v[1], "cache_hit_cny_per_m": v[2]}
                                 for m, v in BL_MODEL_PRICES.items()},
                "discount_programs": programs,
                "models_no_discount": dict(BL_NO_DISCOUNT_MODELS),
                "proof": {
                    "url": TOKEN_PLAN_OVERVIEW_URL,
                    "retrieved_at": NIGHT_PLAN_RETRIEVED_AT,
                    "pricing_url": BAILIAN_PRICING_URL,
                    "quote": "限时夜间折扣：每晚 22:00 - 次日 08:00 调用 qwen3.8-max、qwen3.8-flash 享 4 折。",
                    "note": ("时段折扣只作用于官方点名型号；在用型号未点名，故本卡不参与折扣，"
                             "但套餐内其他型号仍有夜间/空闲折扣，不写「无时段价」。"),
                    "price_note": TARIFF_MODEL_SPEC["bailian"]["price_note"],
                },
            }
        prog = BL_DISCOUNT_PROGRAMS[prog_key]
        in_win, nxt = _bl_window_state(prog_key, local)
        on_name, off_name = prog["window_names"]
        win_name = on_name if in_win else off_name
        mult = prog["multiplier"] if in_win else 1.0
        # next_word = 到下一个边界时会发生什么（进入折扣 / 恢复原价）
        next_word = prog["switch_words"][1 if in_win else 0]  # 窗内→下边界是离开折扣；窗外→进入折扣
        cur = {"in_cny_per_m": round(base_in * mult, 6),
               "out_cny_per_m": round(base_out * mult, 6),
               "cache_hit_cny_per_m": round(base_cache * mult, 6)}
        return {
            "kind": "time_of_use",
            "tz": TZ_NAME,
            "windows": [{"name": on_name, "days": list(prog["days"]), "hours": [list(h) for h in prog["hours"]],
                         "multiplier": prog["multiplier"], "models": list(prog["models"]),
                         "label": prog["label"]}],
            "now": {"window": win_name, "multiplier": mult,
                    "next_switch_at": nxt.isoformat(timespec="seconds"),
                    "model": rep_model, "label": WINDOW_LABELS[win_name], "next_word": next_word,
                    "program": prog_key},
            "prices": cur,
            "base_prices": {"in_cny_per_m": base_in, "out_cny_per_m": base_out,
                            "cache_hit_cny_per_m": base_cache},
            "model_prices": {m: {"in_cny_per_m": v[0], "out_cny_per_m": v[1], "cache_hit_cny_per_m": v[2]}
                             for m, v in BL_MODEL_PRICES.items()},
            "discount_programs": programs,
            "models_no_discount": dict(BL_NO_DISCOUNT_MODELS),
            "proof": {
                "url": TOKEN_PLAN_OVERVIEW_URL,
                "retrieved_at": NIGHT_PLAN_RETRIEVED_AT,
                "pricing_url": BAILIAN_PRICING_URL,
                "quota_url": TOKEN_PLAN_QUOTA_URL,
                "quote": prog["quote"],
                "note": ("依据官方《Token Plan 个人版订阅与权益》「支持的模型」栏，与活动页一致；"
                         "model-pricing 页仅展示原价，不作为时段价依据。"),
                "price_note": TARIFF_MODEL_SPEC["bailian"]["price_note"],
            },
        }
    proofs = {
        "bailian": (
            BAILIAN_PRICING_URL,
            "官方计费页无时段价：单价影响因素只有阶梯计费（按单次请求输入 token 量）、Batch 调用（实时价 50%，与缓存折扣不能同时生效）、上下文缓存（显式创建 125%、命中 10%）、限时折扣（以账单为准）与地域差价；「本文仅展示原价」。",
        ),
        "kimi": (
            KIMI_PRICING_URL,
            "官方按量计费页无峰谷/时段价（影响因素为输入/输出、上下文缓存命中与缓存写入 TTL 档位、Batch 6 折等非时段折扣）；Kimi Code 为订阅套餐，时段只影响额度消耗速度、不影响套餐现金。",
        ),
        "minimax": (
            MINIMAX_PRICING_URL,
            "官方定价页对 MiniMax 自有模型（如 MiniMax-M3.1-Flash）无峰谷/时段价（优先服务 service_tier 为 1.5 倍档位费而非时段价；仅平台三方转售 DeepSeek-Flash 沿用 DeepSeek 峰谷规则，非本卡自有模型）；M Plan 为订阅，时段不影响套餐现金。",
        ),
    }
    url, note = proofs[provider_key]
    return {
        "kind": "flat",
        "tz": TZ_NAME,
        "windows": [],
        "now": {"window": None, "multiplier": 1.0, "next_switch_at": None},
        "prices": dict(zip(("in_cny_per_m", "out_cny_per_m", "cache_hit_cny_per_m"),
                          TARIFF_MODEL_SPEC[provider_key]["list"])),
        "base_prices": dict(zip(("in_cny_per_m", "out_cny_per_m", "cache_hit_cny_per_m"),
                               TARIFF_MODEL_SPEC[provider_key]["list"])),
        "proof": {
            "url": url,
            "retrieved_at": retrieved,
            "note": note,
            "price_note": TARIFF_MODEL_SPEC[provider_key]["price_note"],
        },
    }


def model_cache_stats_30d(model: str, *, now: datetime | None = None, db_path: str | None = None) -> dict:
    """只读统计某模型近 30 天 sessions 缓存命中率。

    口径（与实测全局 98.7887% 一致）：state.db 中 input_tokens 是未命中缓存的新输入 token，
    cache_read_tokens 是缓存命中 token，因此分母 = input_tokens + cache_read_tokens。
    calls 取 SUM(api_call_count)（API 调用次数），同时披露 session_count。
    """
    out = {"model": model, "calls_30d": None, "session_count_30d": None,
           "input_tokens_30d": None, "cache_read_tokens_30d": None,
           "cache_hit_ratio_30d": None, "basis": "insufficient_sample"}
    path = db_path or DB_PATH
    ref = _to_sh(now)
    since = (ref - timedelta(days=30)).timestamp()
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            row = conn.execute(
                "SELECT SUM(COALESCE(api_call_count, 0)), COUNT(*), "
                "SUM(COALESCE(input_tokens, 0)), SUM(COALESCE(cache_read_tokens, 0)) "
                "FROM sessions WHERE model = ? AND started_at >= ?",
                (model, since)).fetchone()
        finally:
            conn.close()
    except Exception:
        return out
    if not row:
        return out
    calls = num_or_none(row[0])
    sessions_n = int(row[1]) if row[1] is not None else 0
    inp = num_or_none(row[2]) or 0
    cach = num_or_none(row[3]) or 0
    out["calls_30d"] = calls
    out["session_count_30d"] = sessions_n
    out["input_tokens_30d"] = inp
    out["cache_read_tokens_30d"] = cach
    if calls is not None and calls >= 20:
        denom = (inp or 0) + (cach or 0)
        out["cache_hit_ratio_30d"] = round(cach / denom, 6) if denom > 0 else None
        out["basis"] = "measured_30d_cache_hit" if out["cache_hit_ratio_30d"] is not None else "insufficient_sample"
    return out


def build_effective_unit(provider_key: str, tariff: dict, stats: dict) -> dict:
    """eff_in = hit*cache_price + (1-hit)*in_price（当前时段单价口径）。"""
    hit = stats.get("cache_hit_ratio_30d") if stats.get("basis") == "measured_30d_cache_hit" else None
    prices = (tariff or {}).get("prices") or {}
    pin, pcache = prices.get("in_cny_per_m"), prices.get("cache_hit_cny_per_m")
    eff = None
    if hit is not None and isinstance(pin, (int, float)) and isinstance(pcache, (int, float)):
        eff = round(hit * pcache + (1.0 - hit) * pin, 6)
    return {
        "model": TARIFF_MODEL_SPEC[provider_key]["model"],
        "basis": stats.get("basis") or "insufficient_sample",
        "cache_hit_ratio_30d": hit,
        "eff_in_cny_per_m": eff,  # 样本不足或单价缺失一律 None（null），绝不写 0
        "in_price_cny_per_m": pin if isinstance(pin, (int, float)) else None,
        "cache_price_cny_per_m": pcache if isinstance(pcache, (int, float)) else None,
        "calls_30d": stats.get("calls_30d"),
        "session_count_30d": stats.get("session_count_30d"),
        "formula": "eff_in = hit*cache_price + (1-hit)*in_price；hit = cache_read/(input+cache_read)",
        "is_cash_for_subscription": provider_key == "deepseek",
        "note": (TARIFF_MODEL_SPEC[provider_key]["price_note"]
                 + ("；DeepSeek 此处为当前时段生效单价口径。" if provider_key == "deepseek"
                    else "；本卡为订阅套餐，该值仅为按量刊例等价参考，现金支出不随 token 变动。")),
    }


def attach_pricing(state: dict, *, now: datetime | None = None, db_path: str | None = None) -> dict:
    """给四家段统一挂上 tariff 与 effective_unit（即使额度探测失败也挂），并附分模型命中率汇总。"""
    ref = _to_sh(now)
    for key in ("kimi", "minimax", "bailian", "deepseek"):
        section = state.get(key)
        if not isinstance(section, dict):
            section = {}
            state[key] = section
        tariff = build_tariff(key, ref)
        stats = model_cache_stats_30d(TARIFF_MODEL_SPEC[key]["model"], now=ref, db_path=db_path)
        eff = build_effective_unit(key, tariff, stats)
        section["tariff"] = tariff
        section["effective_unit"] = eff
        # 自检：basis 非 measured 时 eff_in 必须为 None，绝不拿 0 或全局均值顶替
        assert eff["basis"] != "measured_30d_cache_hit" or eff["eff_in_cny_per_m"] is not None, "effective_unit self-check"
        if eff["basis"] != "measured_30d_cache_hit":
            assert eff["eff_in_cny_per_m"] is None, "insufficient_sample must give null eff_in"
    per_model = {}
    for model in EXTRA_CACHE_MODELS:
        per_model[model] = model_cache_stats_30d(model, now=ref, db_path=db_path)
    state["model_cache_30d"] = per_model
    return state


def ds_estimate_cny(vol: dict) -> float | None:
    """按 token 口径估算当日支出（**仅参考**，不用于限额判定）。"""
    if not vol or not vol.get("calls"):
        return None
    pin, pout, pcache = DS_PRICE["offpeak" if not is_deepseek_peak(datetime.now(SH_TZ)) else "peak"]
    est = (vol.get("input", 0) / 1e6 * pin + vol.get("output", 0) / 1e6 * pout
           + vol.get("cache_read", 0) / 1e6 * pcache)
    return round(est, 4)


def ds_balance_accounting(bal: float) -> dict:
    """按日累计**观测到的余额下降**，得到当日真实现金支出。

    为什么不用「当天第一次运行的余额」当基线：基线若在当天较晚才落，白天早先的支出会被吞掉
    （实测 2026-12-28：16:40 才落基线 → 当日显示 ¥0，而官方口径估算约 ¥6.5–13）。
    这里改成持久化每日余额序列，累加每一次观测到的下降；充值不算支出。
    """
    now = datetime.now(CST)
    day = now.strftime("%Y-%m-%d")
    hist = {"days": {}}
    try:
        hist = json.loads(DS_HISTORY.read_text(encoding="utf-8"))
        if not isinstance(hist.get("days"), dict):
            hist = {"days": {}}
    except Exception:
        hist = {"days": {}}
    days = hist["days"]
    e = days.setdefault(day, {"first": None, "last": None, "spent": 0.0,
                               "topped_up": 0.0, "readings": 0})
    spent = float(e.get("spent") or 0.0)
    topped = float(e.get("topped_up") or 0.0)
    last = e.get("last") or {}
    lb = last.get("balance")
    if lb is not None:
        if bal < lb:
            spent += (lb - bal)
        elif bal > lb:
            topped += (bal - lb)
    e["first"] = e.get("first") or {"ts": now.isoformat(timespec="seconds"), "balance": bal}
    e["last"] = {"ts": now.isoformat(timespec="seconds"), "balance": bal}
    e["spent"] = round(spent, 4)
    e["topped_up"] = round(topped, 4)
    e["readings"] = int(e.get("readings") or 0) + 1
    # 只保留最近 N 天
    if len(days) > DS_HISTORY_DAYS:
        for k in sorted(days)[:-DS_HISTORY_DAYS]:
            days.pop(k, None)
    try:
        tmp = DS_HISTORY.with_suffix(".tmp")
        tmp.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
        os.replace(tmp, DS_HISTORY)
    except OSError:
        pass
    # 基线覆盖度：当天第一次观测距零点多久（越久，当日早先的支出越可能漏计）
    try:
        first_ts = datetime.fromisoformat(e["first"]["ts"])
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        cov = max(0, int((first_ts - midnight).total_seconds() // 60))
    except Exception:
        cov = -1
    return {"today_cny": round(spent, 4), "topped_up_cny": round(topped, 4),
            "baseline_cny": e["first"].get("balance"), "baseline_anchor_ts": e["first"].get("ts"),
            "baseline_coverage_minutes": cov, "readings_today": e["readings"]}


def probe_deepseek(prev_route: dict) -> dict:
    key = ENV.get("DEEPSEEK_API_KEY")
    if not key:
        return {"ok": False, "state": "UNKNOWN", "note": "无 DEEPSEEK_API_KEY"}
    try:
        d = get_json("https://api.deepseek.com/user/balance", key)
    except Exception as e:
        return {"ok": False, "state": "UNKNOWN", "note": f"请求失败 {str(e)[:80]}"}
    bal = None
    for it in d.get("balance_infos") or []:
        if it.get("currency") == "CNY":
            bal = float(it.get("total_balance") or 0)
            break
    avail = d.get("is_available")
    today = datetime.now(CST).strftime("%Y-%m-%d")
    if bal is None:
        return {"ok": False, "state": "UNKNOWN", "note": "余额字段缺失"}
    acct = ds_balance_accounting(bal)
    spent = acct["today_cny"]
    over = spent >= DS_DAILY_LIMIT_CNY
    vol = deepseek_token_volume()
    est = ds_estimate_cny(vol)
    return {
        "ok": True,
        "state": "FAIL" if (avail is False or over) else "OK",
        "lines": [f"DeepSeek 余额 ¥{bal:.2f}，今日已观测支出 ¥{spent:.2f}（限额 ¥{DS_DAILY_LIMIT_CNY:.0f}）"
                  + (f"，token 口径估算约 ¥{est:.2f}" if est is not None else "")],
        "route": {"balance_cny": bal, "today_cny": spent,
                  "today_estimate_cny": est,
                  "estimate_basis": "session_started_today×官方价目（仅参考，非账单）",
                  "topped_up_cny": acct["topped_up_cny"],
                  "baseline_cny": acct["baseline_cny"],
                  "baseline_anchor_ts": acct["baseline_anchor_ts"],
                  "baseline_coverage_minutes": acct["baseline_coverage_minutes"],
                  "readings_today": acct["readings_today"],
                  "limit_cny": DS_DAILY_LIMIT_CNY,
                  "balance_usable": avail is not False, "over_limit": over, "day": today,
                  "volume_today": vol},
    }


def main() -> int:
    prev = {}
    try:
        prev = json.loads(RECEIPT.read_text()).get("checks", {})
    except Exception:
        prev = {}

    checks = {
        "kimi": probe_kimi(),
        "minimax": probe_minimax(),
        "bailian": probe_bailian((prev.get("bailian") or {}).get("route") or {}),
        "deepseek": probe_deepseek((prev.get("deepseek") or {}).get("route") or {}),
    }

    state = {"updated_at": datetime.now(CST).isoformat(timespec="seconds"),
             "ds_daily_limit_cny": DS_DAILY_LIMIT_CNY}
    for name, c in checks.items():
        if c.get("ok") and c.get("route"):
            state[name] = c["route"]
        else:
            state[name] = {"plan_exhausted": False, "error": c.get("note", "unknown")}
    # MiniMax 积分最终结论：接口不暴露 → available=False，且不写任何 credits 数值字段。
    state["minimax"].update(minimax_credits_meta())
    _mm_credits_numbers = [k for k, v in state["minimax"].items()
                           if k.startswith("credits") and isinstance(v, (int, float)) and not isinstance(v, bool)]
    assert state["minimax"]["credits_available"] is False and not _mm_credits_numbers, "MiniMax 积分缺失纪律自检失败"
    # 时段价与有效单价：与额度探测是否成功解耦，四家段一律写入 tariff + effective_unit（只读 state.db）。
    attach_pricing(state, now=datetime.now(SH_TZ))
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
        os.replace(tmp, STATE_PATH)
    except OSError as e:
        print(f"[模型额度体检] 写 state.json 失败: {e}")

    states = [c["state"] for c in checks.values()]
    state_str = ("FAIL" if "FAIL" in states else "WARN" if "WARN" in states
                 else "UNKNOWN" if "UNKNOWN" in states else "OK")
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    prev_state = None
    try:
        prev_state = json.loads(RECEIPT.read_text()).get("state")
    except Exception:
        pass
    tmp = RECEIPT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"ts": datetime.now(CST).isoformat(timespec="seconds"),
                                "state": state_str, "checks": checks}, ensure_ascii=False, indent=1))
    os.replace(tmp, RECEIPT)

    if state_str == prev_state:
        return 0
    if state_str == "OK":
        print(f"[模型额度体检] {datetime.now(CST):%m-%d %H:%M} 恢复正常")
        return 0
    print(f"[模型额度体检·{state_str}] {datetime.now(CST):%m-%d %H:%M}")
    for name, c in checks.items():
        if c["state"] in ("WARN", "FAIL"):
            for ln in c.get("lines", []):
                print(" - " + ln)
        elif c["state"] == "UNKNOWN":
            print(f" - {name}: {c.get('note', '查不到')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
