"""Offline, read-only cost-center aggregation shared by every plugin surface.

No function in this module calls a provider API. Quota data comes from the
collector's state.json; Hermes usage comes from read_only_db_uri().
"""
from __future__ import annotations
try:
    from qr_paths import hermes_home, state_dir
except Exception:  # 插件加载时目录可能不在 sys.path 上
    import importlib.util as _ilu
    import os as _os
    _d = _os.path.dirname(_os.path.abspath(__file__))
    _cands = [_os.path.join(_d, 'qr_paths.py'), _os.path.join(_os.path.dirname(_d), 'qr_paths.py'),
              _os.path.join(_os.path.dirname(_os.path.dirname(_d)), 'qr_paths.py')]
    _qp = next((p for p in _cands if _os.path.isfile(p)), _cands[0])
    _spec = _ilu.spec_from_file_location('_qr_paths', _qp)
    _m = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_m)
    hermes_home, state_dir = _m.hermes_home, _m.state_dir

import json
import math
import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

MAX_STATE_BYTES = 1_048_576
MAX_USAGE_ROWS = 20_000
DEFAULT_STATE_PATH = Path(os.path.join(state_dir(), "state.json"))
DEFAULT_SWITCH_EVENTS_PATH = Path(os.path.join(state_dir(), "state", "switch-events.jsonl"))
DEFAULT_HOME = Path(hermes_home())
CST = timezone(timedelta(hours=8), name="Asia/Shanghai")

PROVIDER_SPECS = (
    {
        "key": "kimi",
        "name": "Kimi",
        "provider": "kimi-coding",
        "kind": "subscription",
        "windows": (("used_5h", "reset_5h", "5 小时"), ("used_month", "reset_month", "月度")),
    },
    {
        "key": "minimax",
        "name": "MiniMax",
        "provider": "minimax-cn",
        "kind": "subscription",
        "windows": (("used_5h", "reset_5h", "当前窗口"), ("used_week", "reset_week", "每周")),
    },
    {
        "key": "bailian",
        "name": "百炼",
        "provider": "alibaba-token-plan-cn",
        "kind": "subscription",
        "windows": (("used_month", "reset_month", "月度"),),
    },
    {"key": "deepseek", "name": "DeepSeek", "provider": "deepseek", "kind": "payg", "windows": ()},
)
SUBSCRIPTION_KEYS = frozenset(spec["key"] for spec in PROVIDER_SPECS if spec["kind"] == "subscription")

# 每个 provider 的「打开控制台」地址；可用环境变量 QUOTA_ROUTER_CONSOLE_URL_<KEY> 或
# state.json 该 provider 段里的 console_url / credits_console_url 覆盖。
CONSOLE_URLS = {
    "kimi": "https://www.kimi.com/code/console",
    "minimax": "https://platform.minimax.cn/console/plan",
    "bailian": "https://bailian.console.aliyun.com/cn-beijing/subscription/token-plan/personal",
    "deepseek": "https://platform.deepseek.com/usage",
}


def _console_url(spec: dict[str, Any], section: Any = None) -> str | None:
    key = str(spec.get("key") or "")
    if isinstance(section, dict):
        for field in ("console_url", "credits_console_url"):
            v = section.get(field)
            if isinstance(v, str) and v.strip():
                return v.strip()
    env = os.environ.get("QUOTA_ROUTER_CONSOLE_URL_" + key.upper())
    if env and env.strip():
        return env.strip()
    return spec.get("console_url") or CONSOLE_URLS.get(key)


def state_path() -> Path:
    return Path(os.environ.get("QUOTA_ROUTER_STATE_PATH", str(DEFAULT_STATE_PATH)))


def database_path(home: str | Path | None = None) -> Path:
    override = os.environ.get("QUOTA_ROUTER_DB_PATH")
    if override:
        return Path(override)
    if home is None:
        home = os.environ.get("HERMES_HOME", str(DEFAULT_HOME))
    return Path(home) / "state.db"


def freshness_limit_seconds() -> float:
    try:
        value = float(os.environ.get("QUOTA_ROUTER_STATE_MAX_AGE_SECONDS", "900"))
        return value if math.isfinite(value) and value > 0 else 900.0
    except (TypeError, ValueError):
        return 900.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _number(value: Any, *, minimum: float | None = None, maximum: float | None = None) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    if minimum is not None and result < minimum:
        return None
    if maximum is not None and result > maximum:
        return None
    return result


def _datetime(value: Any) -> datetime | None:
    try:
        if isinstance(value, datetime):
            result = value
        elif isinstance(value, bool) or value is None:
            return None
        elif isinstance(value, (int, float)):
            number = float(value)
            if not math.isfinite(number):
                return None
            result = datetime.fromtimestamp(number / 1000 if abs(number) > 1e11 else number, timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                result = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                number = float(text)
                result = datetime.fromtimestamp(number / 1000 if abs(number) > 1e11 else number, timezone.utc)
        else:
            return None
        if result.tzinfo is None or result.utcoffset() is None:
            return None
        return result
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _load_state(path: str | Path | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    path = Path(path) if path is not None else state_path()
    now = now or _now()
    result: dict[str, Any] = {
        "document": None,
        "path": str(path),
        "errors": [],
        "as_of": None,
        "age_seconds": None,
        "stale": True,
        "max_age_seconds": freshness_limit_seconds(),
    }
    errors: list[str] = result["errors"]
    try:
        stat = path.stat()
        if not path.is_file():
            errors.append(f"额度缓存不是普通文件：{path}")
            return result
        if stat.st_size > MAX_STATE_BYTES:
            errors.append(f"额度缓存超过 {MAX_STATE_BYTES} 字节上限")
            return result
        document = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            errors.append("额度缓存顶层不是 JSON 对象")
            return result
        result["document"] = document
    except FileNotFoundError:
        errors.append(f"额度缓存不存在：{path}")
        return result
    except json.JSONDecodeError as exc:
        errors.append(f"额度缓存 JSON 损坏（line {exc.lineno}, column {exc.colno}）")
        return result
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        errors.append(f"额度缓存不可读：{type(exc).__name__}: {exc}")
        return result

    fetched = _datetime(document.get("updated_at"))
    if fetched is None:
        errors.append("额度缓存 updated_at 缺失或不是带时区时间；已用文件 mtime 判断新鲜度")
        try:
            fetched = datetime.fromtimestamp(stat.st_mtime, timezone.utc)
        except (OSError, OverflowError, ValueError):
            fetched = None
    result["as_of"] = _iso(fetched)
    if fetched is None:
        errors.append("无法确定额度采集时间")
        return result
    age = max(0.0, (now - fetched.astimezone(timezone.utc)).total_seconds())
    result["age_seconds"] = round(age, 3)
    result["stale"] = age > result["max_age_seconds"]
    if result["stale"]:
        errors.append(f"额度缓存已陈旧：{age:.0f}s，阈值 {result['max_age_seconds']:.0f}s")
    return result


def _empty_card(spec: dict[str, Any], error: str | None = None) -> dict[str, Any]:
    return {
        "key": spec["key"],
        "name": spec["name"],
        "provider": spec["provider"],
        "kind": spec["kind"],
        "status": "error" if error else "unavailable",
        "error": error,
        "used_unit": "percent" if spec["kind"] == "subscription" else None,
        "used_percent": None,
        "remaining_percent": None,
        "windows": [],
        "near_limit": None,
        "plan_exhausted": None,
        "predicted_exhausted": None,
        "availability_label": "快照不可用",
        "credits": None,
        "balance": None,
        "cash_today_cny": None,
        "day": None,
        "console_url": _console_url(spec),
        "pricing": _empty_pricing(),
    }


def _empty_pricing() -> dict[str, Any]:
    return {
        "tariff_kind": None,
        "tariff_now_text": "时段未知",
        "window": None,
        "multiplier": None,
        "next_switch_at": None,
        "next_switch_note": None,
        "list_price_text": "未知",
        "list_price_detail_text": None,
        "effective_price_text": "样本不足，未估算",
        "effective_basis": None,
        "effective_in_cny_per_m": None,
        "cache_hit_ratio_30d": None,
        "savings_note": None,
        "model": None,
        "proof_url": None,
    }


def _strip_cny_prefix(text: str) -> str:
    return text.removeprefix("CNY ") if text.startswith("CNY ") else text


def _fmt_unit_price(value: Any) -> str:
    """每百万 token 单价：比 _fmt_money 多留到 4 位小数，避免谷时/缓存价 0.037 被抹成 0.04；缺失为「未知」。"""
    number = _number(value, minimum=0.0) if value is not None else None
    if number is None:
        return "未知"
    return f"CNY {number:,.4f}"


def _fmt_m_tokens(value: Any) -> str:
    number = _number(value, minimum=0.0) if value is not None else None
    return f"{number:,.2f} M" if number is not None else "未知"


def _fmt_duration_hm(seconds: float | None) -> str:
    if seconds is None or not math.isfinite(seconds):
        return "未知"
    total_min = max(0, int(round(seconds / 60.0)))
    days, rem_min = divmod(total_min, 24 * 60)
    hours, minutes = divmod(rem_min, 60)
    if days > 0:
        return f"{days}d{hours}h" + (f"{minutes}m" if minutes else "")
    if hours > 0:
        return f"{hours}h{minutes}m" if minutes else f"{hours}h"
    return f"{minutes}m" if minutes > 0 else "<1m"


def _pricing_dto(spec: dict[str, Any], section: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """每家卡的时段价 / 标价 / 有效单价 DTO；所有展示文案在此用 _fmt_* 生成，前端只读 *_text。"""
    out = _empty_pricing()
    tariff = section.get("tariff") if isinstance(section.get("tariff"), dict) else None
    eff = section.get("effective_unit") if isinstance(section.get("effective_unit"), dict) else {}
    kind = (tariff or {}).get("kind")
    if kind not in ("time_of_use", "flat"):
        kind = "time_of_use" if spec["key"] == "deepseek" else "flat"
    out["tariff_kind"] = kind

    now_part = (tariff or {}).get("now") if isinstance((tariff or {}).get("now"), dict) else {}
    window = now_part.get("window") if now_part.get("window") in ("peak", "off") else None
    mult = _number(now_part.get("multiplier")) if now_part else None
    next_iso = now_part.get("next_switch_at") if isinstance(now_part.get("next_switch_at"), str) else None
    proof = (tariff or {}).get("proof") if isinstance((tariff or {}).get("proof"), dict) else {}
    out["window"] = window
    out["multiplier"] = mult
    out["next_switch_at"] = next_iso
    out["proof_url"] = proof.get("url") if isinstance(proof.get("url"), str) else None

    ref_now = now or _now()
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    if kind == "flat":
        out["multiplier"] = mult if mult is not None else (1.0 if tariff else None)
        out["tariff_now_text"] = "无时段价（订阅套餐）" if spec["kind"] == "subscription" else "无时段价（按量）"
        out["next_switch_note"] = None
    elif window and mult is not None and next_iso and _datetime(next_iso) is not None:
        next_dt = _datetime(next_iso)
        remain_s = (next_dt - ref_now).total_seconds()
        dur = _fmt_duration_hm(remain_s)
        to_word = "切谷" if window == "peak" else "切峰"
        label = "峰时" if window == "peak" else "谷时"
        out["tariff_now_text"] = f"{label} ×{mult:g}，距下次{to_word} {dur}"
        out["next_switch_note"] = f"距下次切换 {dur}"
    else:
        out["tariff_now_text"] = "时段未知"

    # 标价用 base_prices（峰时原价 / flat 刊例价），不随时段跳动；缺失保持 None → 「未知」
    base_prices = (tariff or {}).get("base_prices") if isinstance((tariff or {}).get("base_prices"), dict) else None
    prices = base_prices or ((tariff or {}).get("prices") if isinstance((tariff or {}).get("prices"), dict) else {})
    pin, pout, pcache = prices.get("in_cny_per_m"), prices.get("out_cny_per_m"), prices.get("cache_hit_cny_per_m")
    if _number(pin, minimum=0.0) is not None and _number(pout, minimum=0.0) is not None:
        out["list_price_text"] = f"{_fmt_money(pin)} / {_strip_cny_prefix(_fmt_money(pout))}"
        suffix = "（峰时刊例原价）" if kind == "time_of_use" else "（按量刊例参考价）"
        out["list_price_detail_text"] = (
            f"输入 {_fmt_money(pin)}/M，输出 {_fmt_money(pout)}/M，缓存命中 {_fmt_unit_price(pcache)}/M {suffix}"
        )

    eff_model = eff.get("model") if isinstance(eff.get("model"), str) else None
    out["list_model"] = now_part.get("model") if isinstance(now_part.get("model"), str) else eff_model
    mp_raw = tariff.get("model_prices") if isinstance(tariff, dict) and isinstance(tariff.get("model_prices"), dict) else None
    mp_rows: list[dict[str, Any]] = []
    if mp_raw:
        for mname, pr in mp_raw.items():
            if not isinstance(pr, dict):
                continue
            i2, o2, c2 = pr.get("in_cny_per_m"), pr.get("out_cny_per_m"), pr.get("cache_hit_cny_per_m")
            if _number(i2, minimum=0.0) is None or _number(o2, minimum=0.0) is None:
                continue
            mp_rows.append({"model": mname, "in_cny_per_m": i2, "out_cny_per_m": o2, "cache_hit_cny_per_m": c2,
                            "text": f"{_fmt_money(i2)} / {_strip_cny_prefix(_fmt_money(o2))}",
                            "detail_text": f"输入 {_fmt_money(i2)}/M，输出 {_fmt_money(o2)}/M，缓存命中 {_fmt_unit_price(c2)}/M"})
    if not mp_rows and out.get("list_model") and out.get("list_price_text"):
        mp_rows = [{"model": out["list_model"], "text": out["list_price_text"], "detail_text": out.get("list_price_detail_text")}]
    out["model_prices"] = mp_rows
    basis = eff.get("basis") if eff.get("basis") in ("measured_30d_cache_hit", "insufficient_sample") else "insufficient_sample"
    out["effective_basis"] = basis
    out["model"] = eff_model
    out["cache_hit_ratio_30d"] = _number(eff.get("cache_hit_ratio_30d"), minimum=0.0, maximum=1.0) if basis == "measured_30d_cache_hit" else None
    eff_val = _number(eff.get("eff_in_cny_per_m"), minimum=0.0) if basis == "measured_30d_cache_hit" else None
    out["effective_in_cny_per_m"] = eff_val
    out["effective_price_text"] = f"{_fmt_unit_price(eff_val)}/M" if eff_val is not None else "样本不足，未估算"
    cur_pin = _number(eff.get("in_price_cny_per_m"), minimum=0.0) or _number((tariff or {}).get("prices", {}).get("in_cny_per_m") if isinstance((tariff or {}).get("prices"), dict) else None, minimum=0.0)
    if eff_val is not None and cur_pin and cur_pin > 0:
        saved_pct = (cur_pin - eff_val) / cur_pin * 100.0
        note = f"按 30 天命中率，缓存使输入实际便宜约 {_fmt_percent(saved_pct)}"
        if spec["kind"] == "subscription":
            note += "（按量刊例等价口径，订阅现金不变）"
        out["savings_note"] = note
    elif basis != "measured_30d_cache_hit":
        out["savings_note"] = "样本不足（30 天 API 调用 <20 次），未估算缓存节省比例"
    return out


def _fmt_count(value: Any, unit: str) -> str:
    """计数文案：缺失返回「未知」而不是 0（_fmt_int 对 None 返回 "0"，这里必须挡住）。"""
    number = _number(value, minimum=0.0) if value is not None else None
    return f"{_fmt_int(number)} {unit}" if number is not None else "未知"


def _base_credits(**extra: Any) -> dict[str, Any]:
    base = {
        "available": False,
        "display_kind": "unavailable",  # money | same_pool | unavailable
        "left": None,
        "total": None,
        "used": None,
        "unit": None,
        "currency": None,
        # money 口径专属字段：其它口径一律为 None，绝不填 0
        "grant_left": None,
        "topup_limit": None,
        "monthly_charge_limit": None,
        "monthly_used": None,
        "auto_refill_enabled": None,
        "console_url": None,
        # 口径文案与后端格式化文案（前端直接展示，不自己算账）
        "label": None,
        "note": None,
        "left_text": "未知",
        "total_text": "未知",
        "remaining_percent_text": "未知",
        # 兼容旧 DTO 字段（仅 Kimi 填值）
        "left_raw": None,
        "total_raw": None,
        "remaining_percent": None,
    }
    base.update(extra)
    return base


def _subscription_credits(key: str, section: dict[str, Any]) -> dict[str, Any]:
    """三家订阅的积分/加量包 DTO：口径在数据层就分死（money / same_pool / unavailable）。"""
    if key == "kimi":
        left = _number(section.get("combined_left_cny"), minimum=0.0)
        total = _number(section.get("combined_total_cny"), minimum=0.0)
        legacy_left = _number(section.get("credits_left_raw"), minimum=0.0)
        legacy_total = _number(section.get("credits_total_raw"), minimum=0.0)
        legacy_pct = (legacy_left / legacy_total * 100.0
                      if legacy_left is not None and legacy_total and legacy_left <= legacy_total else None)
        combined_pct = (left / total * 100.0 if left is not None and total and total > 0 else None)
        auto_refill = section.get("auto_refill_enabled")
        return _base_credits(
            available=left is not None,
            display_kind="money",
            left=left,
            total=total,
            unit="CNY",
            currency="CNY",
            grant_left=_number(section.get("grant_left_cny"), minimum=0.0),
            topup_limit=_number(section.get("topup_limit_cny"), minimum=0.0),
            monthly_charge_limit=_number(section.get("monthly_charge_limit_cny"), minimum=0.0),
            monthly_used=_number(section.get("monthly_used_cny"), minimum=0.0),
            auto_refill_enabled=auto_refill if isinstance(auto_refill, bool) else None,
            label="plan 之外的加量包（钱）",
            note="plan 之外的加量包（钱口径，CNY 元）：combined 余额含充值本金与赠送金；"
                 "另有单次充值上限、月度扣费限额与自动充值开关。与订阅额度百分比是两个口径。",
            left_text=_fmt_money(left),
            total_text=_fmt_money(total),
            remaining_percent_text=_fmt_percent(combined_pct),
            # 保留旧键供未改版的 dashboard 与旧回归读取
            left_raw=str(section.get("credits_left_raw")) if section.get("credits_left_raw") is not None else None,
            total_raw=str(section.get("credits_total_raw")) if section.get("credits_total_raw") is not None else None,
            remaining_percent=legacy_pct,
        )
    if key == "bailian":
        used_c = _number(section.get("used_credits"), minimum=0.0)
        total_c = _number(section.get("total_credits"), minimum=0.0)
        left_c = round(total_c - used_c, 6) if used_c is not None and total_c is not None else None
        if left_c is not None and left_c < 0:
            left_c = 0.0
        basis = section.get("credits_basis") if isinstance(section.get("credits_basis"), str) else "api"
        basis_note = ("；本次为按当前占比折算（非接口直读绝对值）" if basis == "derived_from_ratio" else "")
        return _base_credits(
            available=used_c is not None and total_c is not None,
            display_kind="same_pool",
            basis=basis,
            left=left_c,
            total=total_c,
            used=used_c,
            unit="credits",
            label="Token Plan credits（与月度额度同池）",
            note=("额度本身的 credits 计数：与 Token Plan 月度额度是同一个池，不是 plan 之外的额外积分；"
                  "left 为剩余 credits，used 为已用 credits，占比与上方月度已用百分比同源。" + basis_note),
            left_text=_fmt_count(left_c, "credits"),
            total_text=_fmt_count(total_c, "credits"),
            remaining_percent_text=_fmt_percent(100.0 - used_c / total_c * 100.0
                                                if used_c is not None and total_c else None),
        )
    if key == "minimax":
        mm_note = section.get("credits_note") if isinstance(section.get("credits_note"), str) else None
        console_url = (section.get("credits_console_url")
                       if isinstance(section.get("credits_console_url"), str) and section.get("credits_console_url")
                       else "https://platform.minimax.cn/console/plan")
        return _base_credits(
            available=False,
            display_kind="unavailable",
            console_url=console_url,
            label="M Plan 积分（接口不暴露）",
            note=mm_note or (
                "官方文档明确 remains_percent 与 /v1/admin/balance 均不包含 M Plan 套餐额度与积分，"
                "且 Admin API 仍为 Beta 定向开放；积分余额只能在控制台查看。"
            ),
        )
    return _base_credits()


def _subscription_card(spec: dict[str, Any], section: Any, *, now: datetime | None = None) -> dict[str, Any]:
    if not isinstance(section, dict):
        return _empty_card(spec, f"缺少 {spec['key']} 对象")
    card = _empty_card(spec)
    card["console_url"] = _console_url(spec, section)
    errors: list[str] = []
    if section.get("used_unit") != "percent":
        errors.append("used_unit 必须为 percent；拒绝猜测旧 ratio schema")
    windows = []
    for used_key, reset_key, label in spec["windows"]:
        used = _number(section.get(used_key), minimum=0.0, maximum=100.0)
        if used is None:
            errors.append(f"{used_key} 缺失或超出 0..100")
            continue
        reset = _datetime(section.get(reset_key))
        if reset is None:
            errors.append(f"{reset_key} 缺失或不是带时区时间")
        windows.append({
            "key": used_key.removeprefix("used_"),
            "label": label,
            "used_percent": used,
            "remaining_percent": max(0.0, 100.0 - used),
            "reset_at": _iso(reset),
            "raw": section.get(f"{used_key}_raw"),
        })
    card["windows"] = windows
    if len(windows) != len(spec["windows"]):
        errors.append("额度窗口不完整")
    if windows:
        limiting = max(window["used_percent"] for window in windows)
        card["used_percent"] = limiting
        card["remaining_percent"] = max(0.0, 100.0 - limiting)
    near_limit = section.get("near_limit")
    card["near_limit"] = near_limit if isinstance(near_limit, bool) else any(
        window["used_percent"] >= 95.0 for window in windows
    )
    predicted = section.get("plan_exhausted")
    card["plan_exhausted"] = predicted if isinstance(predicted, bool) else None
    card["predicted_exhausted"] = card["plan_exhausted"]
    if predicted is True:
        card["availability_label"] = "疑似用满，仍可调用"
    elif card["near_limit"]:
        card["availability_label"] = "接近额度上限，仍可调用"
    else:
        card["availability_label"] = "订阅可用（以实际响应为准）"

    if spec["key"] == "kimi":
        left = _number(section.get("credits_left_raw"), minimum=0.0)
        total = _number(section.get("credits_total_raw"), minimum=0.0)
        if left is None or total is None or total <= 0 or left > total:
            errors.append("Kimi credits 原始值无效")
    # 积分/加量包统一 DTO：子字段缺失一律写 null（None），不写 0，也不把卡片状态打挂。
    card["credits"] = _subscription_credits(spec["key"], section)
    card["pricing"] = _pricing_dto(spec, section, now=now)
    card["status"] = "error" if errors else "ok"
    card["error"] = "；".join(errors) if errors else None
    return card


def _deepseek_card(spec: dict[str, Any], section: Any, *, now: datetime | None = None) -> dict[str, Any]:
    if not isinstance(section, dict):
        return _empty_card(spec, "缺少 deepseek 对象")
    card = _empty_card(spec)
    card["console_url"] = _console_url(spec, section)
    errors: list[str] = []
    balance = _number(section.get("balance_cny"), minimum=0.0)
    usable = section.get("balance_usable")
    today = _number(section.get("today_cny"), minimum=0.0)
    if balance is None:
        errors.append("balance_cny 缺失或非法")
    if not isinstance(usable, bool):
        errors.append("balance_usable 缺失或不是 bool")
    if today is None:
        errors.append("today_cny 缺失或非法")
    card["balance"] = {"amount_cny": balance, "currency": "CNY", "usable": usable}
    card["cash_today_cny"] = today
    # 日限额（按量预算的硬约束）：用于把 payg 卡的「今日已用占比」画成与订阅卡同构的进度条，
    # 避免按量卡内容少、被 grid 等高拉出空洞。
    card["day_limit_cny"] = _number(section.get("limit_cny"), minimum=0.0)
    # token 口径估算（仅参考，不是账单）：余额差值受基线锚定时点影响，估算能补上当日早先的盲区
    estimate = _number(section.get("today_estimate_cny"), minimum=0.0) if isinstance(section, dict) else None
    card["cash_today_estimate_cny"] = estimate
    card["estimate_basis"] = section.get("estimate_basis") if isinstance(section, dict) else None
    card["baseline_anchor_ts"] = section.get("baseline_anchor_ts") if isinstance(section, dict) else None
    card["baseline_coverage_minutes"] = section.get("baseline_coverage_minutes") if isinstance(section, dict) else None
    card["day"] = section.get("day") if isinstance(section.get("day"), str) else None
    card["near_limit"] = bool(section.get("over_limit")) if isinstance(section.get("over_limit"), bool) else None
    card["availability_label"] = "按量余额可用" if usable is True else "按量余额状态未知或不可用"
    card["pricing"] = _pricing_dto(spec, section, now=now)
    card["status"] = "error" if errors else "ok"
    card["error"] = "；".join(errors) if errors else None
    return card


def _selection(cards: list[dict[str, Any]]) -> dict[str, Any]:
    # Procurement order is not usage order. All three subscriptions are already
    # paid for, so rank by the most constrained window's remaining percentage.
    # plan_exhausted is only a prediction and never removes a candidate.
    subscriptions = [card for card in cards if card["kind"] == "subscription" and card["status"] == "ok"
                     and card["remaining_percent"] is not None]
    subscriptions.sort(key=lambda card: (-float(card["remaining_percent"]), str(card["key"])))
    deepseek = [card for card in cards if card["key"] == "deepseek" and card["status"] == "ok"
                and card["balance"] and card["balance"].get("usable") is True]
    ranked = subscriptions + deepseek
    ranking = []
    for card in ranked:
        ranking.append({
            "key": card["key"],
            "name": card["name"],
            "provider": card["provider"],
            "remaining_percent": card["remaining_percent"],
            "basis": "最受限订阅窗口剩余百分比" if card["kind"] == "subscription" else "按量；已付订阅之后",
            "predicted_exhausted": card["predicted_exhausted"],
        })
    preferred = ranking[0] if ranking else None
    candidate = ranking[1] if len(ranking) > 1 else None
    return {
        "policy": "采购顺序 ≠ 使用顺序；优先消耗已付费且剩余额度最多的订阅，DeepSeek 按量居后",
        "preferred": preferred,
        "next_candidate": candidate,
        "ranking": ranking,
    }


def overview(*, home: str | Path | None = None, profile: str = "default", now: datetime | None = None) -> dict[str, Any]:
    del home  # Quota is gateway-wide; the DB remains profile-scoped in spend().
    state = _load_state(now=now)
    document = state["document"]
    cards = []
    for spec in PROVIDER_SPECS:
        section = document.get(spec["key"]) if isinstance(document, dict) else None
        if document is None:
            card = _empty_card(spec, "；".join(state["errors"]) or "额度缓存不可用")
        elif spec["kind"] == "subscription":
            card = _subscription_card(spec, section, now=now)
        else:
            card = _deepseek_card(spec, section, now=now)
        cards.append(card)
    errors = list(state["errors"])
    for card in cards:
        if card["error"] and card["error"] not in errors:
            errors.append(f"{card['name']}: {card['error']}")
    return {
        "ok": not errors,
        "profile": profile,
        "as_of": state["as_of"],
        "source": "state.json collector cache; no provider request",
        "stale": state["stale"],
        "collector": {**{key: value for key, value in state.items() if key != "document"},
                      "readable": state["document"] is not None},
        "providers": cards,
        "selection": _selection(cards),
        "errors": errors,
        "cost_semantics": {
            "quota": "订阅额度窗口；plan_exhausted 仅为比例预测，不代表请求被拒",
            "usage": "订阅内 token/请求用量在 /spend；estimated_cost_usd 仅为估值",
            "cash": "只有 DeepSeek 余额差值是本地可得的真实现金口径，币种 CNY",
            "pricing": "标价（刊例单价）vs 有效单价（按 30 天实测缓存命中率加权的输入单价）vs 现金支出（DeepSeek 余额差值或已付订阅套餐费）三者口径不同、不可互相替代",
        },
    }


def _open_readonly(path: Path) -> sqlite3.Connection:
    from sqlite_support import read_only_db_uri

    return sqlite3.connect(read_only_db_uri(path), uri=True, timeout=2.0)


def _database_status(home: str | Path | None = None) -> dict[str, Any]:
    path = database_path(home)
    try:
        connection = _open_readonly(path)
        try:
            connection.execute("SELECT 1").fetchone()
        finally:
            connection.close()
        return {"status": "ok", "path": str(path), "mode": "read_only_db_uri", "error": None}
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        return {"status": "error", "path": str(path), "mode": "read_only_db_uri",
                "error": f"state.db 只读打开失败：{type(exc).__name__}: {exc}"}


def health(*, home: str | Path | None = None, profile: str = "default") -> dict[str, Any]:
    snap = overview(home=home, profile=profile)
    database = _database_status(home)
    errors = list(snap["errors"])
    if database["error"]:
        errors.append(database["error"])
    fresh = bool(snap["as_of"]) and not snap["stale"] and snap["collector"]["readable"]
    status = "ok" if fresh and not errors else ("stale" if snap["stale"] else "degraded")
    return {
        "ok": status == "ok",
        "status": status,
        "profile": profile,
        "collector": {
            "fresh": fresh,
            "as_of": snap["as_of"],
            "age_seconds": snap["collector"]["age_seconds"],
            "stale": snap["stale"],
            "max_age_seconds": snap["collector"]["max_age_seconds"],
            "source": "state.json collector cache",
        },
        "providers": [{"key": card["key"], "status": card["status"], "error": card["error"]}
                      for card in snap["providers"]],
        "database": database,
        "errors": errors,
    }


def _vendor(provider: Any, base_url: Any, model: Any) -> str:
    provider_text = str(provider or "").strip().lower()
    base_text = str(base_url or "").strip().lower()
    model_text = str(model or "").strip().lower()
    try:
        hostname = (urlsplit(base_text).hostname or "").lower()
    except ValueError:
        hostname = ""
    if provider_text in {"kimi-coding", "kimi", "moonshot", "kimi-for-coding"}:
        return "kimi"
    if provider_text in {"minimax-cn", "minimax-china", "minimax_cn"}:
        return "minimax"
    if provider_text in {"alibaba-token-plan-cn", "dashscope-token-plan-cn"}:
        return "bailian"
    if provider_text in {"bailian", "dashscope", "alibaba"} and (
        hostname.endswith("aliyuncs.com") or model_text.startswith("qwen")
    ):
        return "bailian"
    if provider_text in {"deepseek", "deepseek-chat", "deep-seek"}:
        return "deepseek"
    # Custom provider ids are classified only by explicit known hosts. Legacy
    # rows with neither provider nor base_url stay other/unknown; a model-name
    # prefix alone is not sufficient evidence for billing attribution.
    if hostname in {"api.kimi.com", "api.moonshot.ai"}:
        return "kimi"
    if hostname in {"api.minimaxi.com", "api.minimax.io"}:
        return "minimax"
    if hostname == "api.deepseek.com":
        return "deepseek"
    if hostname.endswith("aliyuncs.com"):
        return "bailian"
    return "other"


def _day(value: Any) -> str:
    parsed = _datetime(value)
    if parsed is None:
        return "unknown"
    return parsed.astimezone(CST).date().isoformat()


def _metric(row: sqlite3.Row, key: str) -> float:
    value = _number(row[key], minimum=0.0)
    return float(value or 0.0)


def _new_bucket() -> dict[str, float]:
    return {
        "calls": 0.0, "input_tokens": 0.0, "output_tokens": 0.0,
        "cache_read_tokens": 0.0, "cache_write_tokens": 0.0,
        "reasoning_tokens": 0.0, "total_tokens": 0.0,
        "estimated_cost_usd": 0.0, "actual_cost_usd": 0.0,
        "unknown_calls": 0.0, "unknown_tokens": 0.0, "included_calls": 0.0,
    }


def _add_row(bucket: dict[str, float], row: sqlite3.Row) -> None:
    calls = _metric(row, "api_call_count")
    input_tokens = _metric(row, "input_tokens")
    output_tokens = _metric(row, "output_tokens")
    cache_read = _metric(row, "cache_read_tokens")
    cache_write = _metric(row, "cache_write_tokens")
    reasoning = _metric(row, "reasoning_tokens")
    tokens = input_tokens + output_tokens + cache_read + cache_write
    bucket["calls"] += calls
    bucket["input_tokens"] += input_tokens
    bucket["output_tokens"] += output_tokens
    bucket["cache_read_tokens"] += cache_read
    bucket["cache_write_tokens"] += cache_write
    bucket["reasoning_tokens"] += reasoning
    bucket["total_tokens"] += tokens
    bucket["estimated_cost_usd"] += _metric(row, "estimated_cost_usd")
    bucket["actual_cost_usd"] += _metric(row, "actual_cost_usd")
    if row["cost_status"] in (None, "unknown"):
        bucket["unknown_calls"] += calls
        bucket["unknown_tokens"] += tokens
    if row["cost_status"] == "included":
        bucket["included_calls"] += calls


def _clean_bucket(bucket: dict[str, float]) -> dict[str, Any]:
    integer_fields = {
        "calls", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
        "reasoning_tokens", "total_tokens", "unknown_calls", "unknown_tokens", "included_calls",
    }
    return {key: (int(round(value)) if key in integer_fields else round(value, 12)) for key, value in bucket.items()}


def _buckets(groups: dict[Any, dict[str, float]], *, keys: Iterable[str]) -> list[dict[str, Any]]:
    result = []
    for group_key, bucket in groups.items():
        if not isinstance(group_key, tuple):
            group_key = (group_key,)
        item = dict(zip(keys, group_key))
        item.update(_clean_bucket(bucket))
        result.append(item)
    result.sort(key=lambda item: tuple(str(item.get(key, "")) for key in keys))
    return result


def _sum_buckets(buckets: Iterable[dict[str, Any]]) -> dict[str, Any]:
    total = _new_bucket()
    for bucket in buckets:
        for key in total:
            total[key] += float(bucket.get(key, 0.0))
    return _clean_bucket(total)


def _local_is_ds_peak(local: datetime, windows: list[Any] | None) -> bool:
    """按 tariff.windows（peak 窗 days/hours）判定；缺省回退官方周一至周五 9-12、14-18。"""
    days = {1, 2, 3, 4, 5}
    spans = [(9, 12), (14, 18)]
    if isinstance(windows, list):
        for w in windows:
            if isinstance(w, dict) and w.get("name") == "peak":
                if isinstance(w.get("days"), list) and w["days"]:
                    try:
                        days = {int(x) for x in w["days"]}
                    except (TypeError, ValueError):
                        pass
                if isinstance(w.get("hours"), list) and w["hours"]:
                    parsed = []
                    for pair in w["hours"]:
                        if isinstance(pair, (list, tuple)) and len(pair) == 2:
                            try:
                                parsed.append((int(pair[0]), int(pair[1])))
                            except (TypeError, ValueError):
                                continue
                    if parsed:
                        spans = parsed
    if local.isoweekday() not in days:
        return False
    mins = local.hour * 60 + local.minute
    return any(h1 * 60 <= mins < h2 * 60 for h1, h2 in spans)


def _ds_peak_split(*, days: int, start: datetime, path: Path, db_ok: bool, tariff_section: Any) -> dict[str, Any]:
    """近 N 天 DeepSeek 峰/谷拆分（按 sessions.started_at 换算 Asia/Shanghai 落桶）。

    估值口径：峰桶按峰时刊例价、谷桶按谷时半价（缓存读按对应缓存命中价），
    归属粒度为 session 累计 token（与 spend 其余部分同源），建议仅为文案、不改路由。
    """
    pin_peak, pout_peak, pcache_peak = 2.0, 8.0, 0.04
    pin_off, pout_off, pcache_off = 1.0, 4.0, 0.02
    if isinstance(tariff_section, dict):
        tariff = tariff_section.get("tariff") if isinstance(tariff_section.get("tariff"), dict) else {}
        windows = tariff.get("windows")
        bp = tariff.get("base_prices") if isinstance(tariff.get("base_prices"), dict) else {}
        cur_p = tariff.get("prices") if isinstance(tariff.get("prices"), dict) else {}
        pin_peak = _number(bp.get("in_cny_per_m")) or pin_peak
        pout_peak = _number(bp.get("out_cny_per_m")) or pout_peak
        pcache_peak = _number(bp.get("cache_hit_cny_per_m"))
        if pcache_peak is None:
            pcache_peak = 0.04
        pin_off, pout_off = round(pin_peak * 0.5, 6), round(pout_peak * 0.5, 6)
        pcache_off = round(pcache_peak * 0.5, 6)
    else:
        windows = None

    sums = {
        "peak": {"calls": 0, "inp": 0, "out": 0, "cache": 0},
        "off": {"calls": 0, "inp": 0, "out": 0, "cache": 0},
    }
    read_ok = False
    if db_ok:
        try:
            connection = _open_readonly(path)
            try:
                rows = connection.execute(
                    """SELECT s.started_at AS started_at, u.api_call_count AS api_call_count,
                              u.input_tokens AS input_tokens, u.output_tokens AS output_tokens,
                              u.cache_read_tokens AS cache_read_tokens
                       FROM session_model_usage AS u JOIN sessions AS s ON s.id = u.session_id
                       WHERE u.billing_provider = 'deepseek' AND s.started_at >= ?
                       LIMIT ?""",
                    (start.timestamp(), MAX_USAGE_ROWS + 1),
                ).fetchall()
                for started, calls, inp, out, cache in rows:
                    dt = _datetime(started)
                    if dt is None:
                        continue
                    local = dt.astimezone(CST)
                    bucket = sums["peak" if _local_is_ds_peak(local, windows) else "off"]
                    bucket["calls"] += int(_number(calls, minimum=0.0) or 0)
                    bucket["inp"] += _number(inp, minimum=0.0) or 0.0
                    bucket["out"] += _number(out, minimum=0.0) or 0.0
                    bucket["cache"] += _number(cache, minimum=0.0) or 0.0
                read_ok = True
            finally:
                connection.close()
        except (OSError, sqlite3.Error, RuntimeError, ValueError):
            read_ok = False

    prices = {
        "peak": (pin_peak, pout_peak, pcache_peak),
        "off": (pin_off, pout_off, pcache_off),
    }
    out_buckets: dict[str, Any] = {}
    for key, label in (("peak", "峰段"), ("off", "谷段")):
        s = sums[key]
        pin, pout, pcache = prices[key]
        est = round((s["inp"] * pin + s["out"] * pout + s["cache"] * pcache) / 1e6, 4) if read_ok else None
        new_m = round(s["inp"] / 1e6, 6) if read_ok else None
        out_m = round(s["out"] / 1e6, 6) if read_ok else None
        out_buckets[key] = {
            "window": key,
            "label": label,
            "calls": s["calls"] if read_ok else None,
            "new_input_m": new_m,
            "input_m": new_m,
            "output_m": out_m,
            "est_cny": est,
            "calls_text": _fmt_int(s["calls"]) if read_ok else "未知",
            "new_input_m_text": _fmt_m_tokens(new_m),
            "output_m_text": _fmt_m_tokens(out_m),
            "est_cny_text": _fmt_money(est, "CNY"),
        }

    savings_cny: float | None = None
    if read_ok:
        ps = sums["peak"]
        # 同一批峰段 token 改按谷价计费的差额
        moved_cost = (ps["inp"] * pin_off + ps["out"] * pout_off + ps["cache"] * pcache_off) / 1e6
        peak_cost_raw = ps["inp"] * pin_peak + ps["out"] * pout_peak + ps["cache"] * pcache_peak
        savings_cny = round((peak_cost_raw / 1e6) - moved_cost, 4)
    if not read_ok:
        suggestion = "账本暂不可读，峰谷拆分未知"
        summary = "峰谷拆分数据暂不可用"
    elif sums["peak"]["calls"] > 0:
        suggestion = f"若把峰段 {_fmt_int(sums['peak']['calls'])} 次调用挪到谷时，约可省 {_fmt_money(savings_cny, 'CNY')}"
        summary = (
            f"峰段 {_fmt_int(out_buckets['peak']['calls'])} 次 · 估值 {_fmt_money(out_buckets['peak']['est_cny'], 'CNY')} ｜ "
            f"谷段 {_fmt_int(out_buckets['off']['calls'])} 次 · 估值 {_fmt_money(out_buckets['off']['est_cny'], 'CNY')}"
        )
    else:
        suggestion = f"近 {days} 天峰段暂无 DeepSeek 调用，无需挪时段"
        summary = (
            f"峰段 {_fmt_int(out_buckets['peak']['calls'])} 次 · 估值 {_fmt_money(out_buckets['peak']['est_cny'], 'CNY')} ｜ "
            f"谷段 {_fmt_int(out_buckets['off']['calls'])} 次 · 估值 {_fmt_money(out_buckets['off']['est_cny'], 'CNY')}"
        )
    return {
        "days": days,
        "timezone": "Asia/Shanghai",
        "peak": out_buckets["peak"],
        "off": out_buckets["off"],
        "shift_savings_cny": savings_cny,
        "summary_text": summary,
        "suggestion_text": suggestion,
        "is_advice_only": True,
        "attribution": "按 sessions.started_at（换算 Asia/Shanghai）把整个 session 的累计 token 归入单一峰/谷桶；估值为按对应时段刊例价的 token 估算，非账单",
        "routing_note": "仅为时段挪移文案建议，不改变任何路由派单行为",
    }


def spend(days: int = 7, *, home: str | Path | None = None, profile: str = "default",
          now: datetime | None = None) -> dict[str, Any]:
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 3650:
        raise ValueError("days 必须是 1..3650 的整数")
    now = now or _now()
    start = now - timedelta(days=days)
    path = database_path(home)
    errors: list[str] = []
    daily: dict[str, dict[str, float]] = defaultdict(_new_bucket)
    profiles: dict[str, dict[str, float]] = defaultdict(_new_bucket)
    vendors: dict[str, dict[str, float]] = defaultdict(_new_bucket)
    models: dict[tuple[str, str], dict[str, float]] = defaultdict(_new_bucket)
    tasks: dict[tuple[str, str], dict[str, float]] = defaultdict(_new_bucket)
    row_count = 0
    truncated = False
    database = _database_status(home)
    if database["status"] == "ok":
        query = """
            SELECT s.profile_name AS profile_name, s.started_at AS started_at,
                   u.model AS model, u.billing_provider AS billing_provider,
                   u.billing_base_url AS billing_base_url, u.billing_mode AS billing_mode,
                   u.task AS task, u.api_call_count AS api_call_count,
                   u.input_tokens AS input_tokens, u.output_tokens AS output_tokens,
                   u.cache_read_tokens AS cache_read_tokens, u.cache_write_tokens AS cache_write_tokens,
                   u.reasoning_tokens AS reasoning_tokens,
                   u.estimated_cost_usd AS estimated_cost_usd, u.actual_cost_usd AS actual_cost_usd,
                   u.cost_status AS cost_status, u.cost_source AS cost_source
            FROM session_model_usage AS u
            JOIN sessions AS s ON s.id = u.session_id
            WHERE s.started_at >= ?
            ORDER BY s.started_at, s.id, u.model, u.billing_provider, u.billing_base_url,
                     u.billing_mode, u.task
            LIMIT ?
        """
        try:
            connection = _open_readonly(path)
            try:
                connection.row_factory = sqlite3.Row
                rows = connection.execute(query, (start.timestamp(), MAX_USAGE_ROWS + 1)).fetchall()
                truncated = len(rows) > MAX_USAGE_ROWS
                rows = rows[:MAX_USAGE_ROWS]
                for row in rows:
                    row_count += 1
                    day = _day(row["started_at"])
                    row_profile = str(row["profile_name"] or profile)
                    vendor = _vendor(row["billing_provider"], row["billing_base_url"], row["model"])
                    model = str(row["model"] or "unknown")
                    task = str(row["task"] or "main")
                    for bucket in (daily[day], profiles[row_profile], vendors[vendor],
                                   models[(vendor, model)], tasks[(vendor, task)]):
                        _add_row(bucket, row)
            finally:
                connection.close()
            if truncated:
                errors.append(f"结果超过 {MAX_USAGE_ROWS} 行，已截断；请缩短 days")
        except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
            errors.append(f"用量查询失败：{type(exc).__name__}: {exc}")
            daily.clear(); profiles.clear(); vendors.clear(); models.clear(); tasks.clear()
            row_count = 0
            database = {"status": "error", "path": str(path), "mode": "read_only_db_uri",
                        "error": errors[-1]}
    else:
        errors.append(database["error"] or "state.db 不可读")

    daily_items = _buckets(daily, keys=("day",))
    profile_items = _buckets(profiles, keys=("profile",))
    vendor_items = _buckets(vendors, keys=("provider",))
    model_items = _buckets(models, keys=("provider", "model"))
    task_items = _buckets(tasks, keys=("provider", "task"))
    totals = _sum_buckets(vendor_items)
    subscription_items = [item for item in vendor_items if item["provider"] in SUBSCRIPTION_KEYS]
    subscription_totals = _sum_buckets(subscription_items)

    state = _load_state(now=now)
    deepseek = state["document"].get("deepseek") if isinstance(state["document"], dict) else None
    cash_today = _number(deepseek.get("today_cny"), minimum=0.0) if isinstance(deepseek, dict) else None
    cash_day = deepseek.get("day") if isinstance(deepseek, dict) and isinstance(deepseek.get("day"), str) else None
    if isinstance(deepseek, dict):
        balance = _number(deepseek.get("balance_cny"), minimum=0.0)
        usable = deepseek.get("balance_usable") if isinstance(deepseek.get("balance_usable"), bool) else None
    else:
        balance = None
        usable = None
    cash = {
        "provider": "deepseek",
        "currency": "CNY",
        "observed_day": cash_day,
        "observed_today_cny": cash_today,
        "today_estimate_cny": (deepseek.get("today_estimate_cny")
                               if isinstance(deepseek, dict) else None),
        "estimate_basis": (deepseek.get("estimate_basis")
                           if isinstance(deepseek, dict) else None),
        "baseline_anchor_ts": (deepseek.get("baseline_anchor_ts")
                               if isinstance(deepseek, dict) else None),
        "baseline_coverage_minutes": (deepseek.get("baseline_coverage_minutes")
                                       if isinstance(deepseek, dict) else None),
        "balance_cny": balance,
        "balance_usable": usable,
        "source": "DeepSeek 余额差值（state.json 缓存）",
        "coverage": "仅采集器当前自然日；不能分摊到 Hermes session/model，也不能重建多日流水",
        "is_actual_cash": cash_today is not None,
    }
    return {
        "ok": not errors,
        "profile": profile,
        "days": days,
        "window": {"start": start.isoformat(), "end": now.isoformat(), "timezone": "Asia/Shanghai"},
        "attribution": "Hermes 会话归属日：整个 session 的累计行归入 sessions.started_at；不是逐调用自然日流水",
        "source": {"hermes": "state.db via read_only_db_uri", "quota_cash": "state.json collector cache"},
        "database": database,
        "row_count": row_count,
        "truncated": truncated,
        "totals": totals,
        "daily": daily_items,
        "by_profile": profile_items,
        "by_provider": vendor_items,
        "by_model": model_items,
        "by_task": task_items,
        "subscription_usage": {
            **subscription_totals,
            "estimated_equivalent_usd": subscription_totals["estimated_cost_usd"],
            "estimated_savings_usd": subscription_totals["estimated_cost_usd"],
            "is_estimate": True,
            "label": "订阅内用量的等价成本/节省金额仅为 Hermes 估算，不是订阅账单或实际退款",
        },
        "hermes_ledger": {
            "estimated_cost_usd": totals["estimated_cost_usd"],
            "actual_cost_usd": totals["actual_cost_usd"],
            "note": "estimated 与 actual 分栏；不对 actual/estimated 使用 COALESCE，不与 CNY 现金相加",
        },
        "cash_expenditure": cash,
        "deepseek_peak_split": _ds_peak_split(
            days=days, start=start, path=path, db_ok=(database["status"] == "ok"),
            tariff_section=deepseek if isinstance(deepseek, dict) else None,
        ),
        "cost_semantics": {
            "layer_1": "订阅额度见 /overview 的 used/remaining/reset/near_limit",
            "layer_2": "订阅内用量为本响应 subscription_usage；美元数为估算",
            "layer_3": "真实现金支出仅为 cash_expenditure 的 DeepSeek CNY 余额差值",
        },
        "errors": errors,
    }


def read_switch_events(limit: int = 200) -> list[dict[str, Any]]:
    """读取插件记录的换家/额度失败事件（按 ts 倒序返回，供后续前端下钻；只读本地 JSONL，不联网）。

    路径默认 /opt/share/ops/quota-router/state/switch-events.jsonl，可用环境变量
    QUOTA_ROUTER_SWITCH_EVENTS_PATH 覆盖。坏行/半截行跳过；文件不存在返回空列表。
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        limit = 200
    limit = min(limit, 5000)
    path = Path(os.environ.get("QUOTA_ROUTER_SWITCH_EVENTS_PATH", str(DEFAULT_SWITCH_EVENTS_PATH)))
    items: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeError):
        return []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(obj, dict):
            items.append(obj)
    items.reverse()  # 同秒时间戳相同时，后写入文件的行优先（符合时间倒序直觉）
    items.sort(key=lambda row: str(row.get("ts") or ""), reverse=True)
    return items[:limit]


def _fmt_percent(value: Any) -> str:
    """与前端一致的百分比口径：最多 2 位小数，极小值 <0.01%，极近 100% 用 ≈100%。"""
    number = _number(value) if value is not None else None
    if number is None:
        return "未知"
    if number <= 0:
        return "0%"
    if number >= 100:
        return "100%"
    if number < 0.005:
        return "<0.01%"
    if number >= 99.995:
        return "≈100%"
    text = f"{number:.2f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _fmt_money(value: Any, currency: str = "CNY") -> str:
    """金额固定 2 位小数 + 千分位 + 币种代码；禁止原始浮点直出。"""
    number = _number(value) if value is not None else None
    if number is None:
        return "未知"
    return f"{currency} {number:,.2f}"


def _fmt_int(value: Any) -> str:
    number = _number(value)
    return "0" if number is None else f"{int(round(number)):,}"


def format_overview(data: dict[str, Any]) -> str:
    freshness = "陈旧" if data.get("stale") else "新鲜"
    lines = [f"成本中心总览｜采集 {data.get('as_of') or '未知'}｜{freshness}"]
    for card in data.get("providers", []):
        if card["kind"] == "payg":
            balance = card.get("balance") or {}
            amount = balance.get("amount_cny")
            est = card.get('cash_today_estimate_cny')
            est_txt = (f"token 口径估算约 {_fmt_money(est)}（仅参考，非账单）；"
                       if est is not None else "")
            lines.append(f"- DeepSeek：余额 {_fmt_money(amount)}；"
                         f"今日余额差值支出 {_fmt_money(card.get('cash_today_cny'))}；"
                         f"{est_txt}"
                         f"{card.get('availability_label', '')}")
            if card.get("error"):
                lines.append(f"  错误：{card['error']}")
            continue
        lines.append(f"- {card['name']}：余量 {_fmt_percent(card.get('remaining_percent'))}"
                     f"（最受限窗口）；{card.get('availability_label', '')}")
        for window in card.get("windows", []):
            lines.append(f"  {window['label']}：已用 {_fmt_percent(window['used_percent'])}，"
                         f"剩余 {_fmt_percent(window['remaining_percent'])}，重置 {window.get('reset_at') or '未知'}")
        credits = card.get("credits")
        if credits and credits.get("display_kind") == "money":
            lines.append(
                f"  {credits.get('label')}：剩余 {_fmt_money(credits.get('left'))} / "
                f"{_fmt_money(credits.get('total'))}（剩余占比 {credits.get('remaining_percent_text')}）；"
                f"含赠送余量 {_fmt_money(credits.get('grant_left'))}，单次充值上限 {_fmt_money(credits.get('topup_limit'))}，"
                f"月度扣费限额 {_fmt_money(credits.get('monthly_charge_limit'))}，本月已扣 {_fmt_money(credits.get('monthly_used'))}，"
                f"自动充值{'开启' if credits.get('auto_refill_enabled') else ('关闭' if credits.get('auto_refill_enabled') is False else '未知')}"
            )
        elif credits and credits.get("display_kind") == "same_pool":
            lines.append(
                f"  {credits.get('label')}：剩余 {credits.get('left_text')}（总额 {credits.get('total_text')}，"
                f"剩余占比 {credits.get('remaining_percent_text')}；与月度额度同池，非额外积分）"
            )
        elif credits and credits.get("display_kind") == "unavailable":
            lines.append(f"  {credits.get('label')}：接口不返回积分余额（可在控制台查看）")
        if card.get("error"):
            lines.append(f"  错误：{card['error']}")
    selection = data.get("selection", {})
    preferred = selection.get("preferred")
    candidate = selection.get("next_candidate")
    lines.append(f"当前首选：{preferred['name'] + '（' + _fmt_percent(preferred.get('remaining_percent')) + '）' if preferred else '无可用快照'}")
    lines.append(f"下一候选：{candidate['name'] if candidate else '无'}")
    lines.append("选择原则：采购顺序 ≠ 使用顺序；疑似用满不等于请求被拒，已耗尽需厂商明确拒绝并提示额度用尽。")
    for error in data.get("errors", []):
        lines.append(f"采集警告：{error}")
    return "\n".join(lines)


def format_spend(data: dict[str, Any]) -> str:
    subscription = data.get("subscription_usage", {})
    ledger = data.get("hermes_ledger", {})
    cash = data.get("cash_expenditure", {})
    lines = [
        f"近 {data.get('days')} 天用量｜身份={data.get('profile')}｜{data.get('attribution')}",
        f"订阅内用量：{_fmt_int(subscription.get('calls'))} 次请求，{_fmt_int(subscription.get('total_tokens'))} tokens；"
        f"等价成本/节省约 {_fmt_money(subscription.get('estimated_savings_usd'), 'USD')}（估算，非订阅账单）",
        f"账本对照（估值 vs 实际）：估值 {_fmt_money(ledger.get('estimated_cost_usd'), 'USD')}，"
        f"实际 {_fmt_money(ledger.get('actual_cost_usd'), 'USD')}（分栏，不相加）",
        f"真实现金支出：DeepSeek {cash.get('observed_day') or '未知日'} "
        f"{_fmt_money(cash.get('observed_today_cny'))}"
        "（余额差值；仅当前采集日）",
    ]
    split = data.get("deepseek_peak_split")
    if isinstance(split, dict) and split.get("summary_text"):
        lines.append(f"DeepSeek 峰谷拆分：{split['summary_text']}；{split.get('suggestion_text') or ''}")
    by_provider = data.get("by_provider", [])
    if by_provider:
        lines.append("分厂商：" + "；".join(
            f"{item['provider']} {_fmt_int(item['total_tokens'])} tokens/{_fmt_int(item['calls'])} 次"
            for item in by_provider
        ))
    else:
        lines.append("分厂商：窗口内没有可展示的 session_model_usage 行，或数据库不可读")
    for error in data.get("errors", []):
        lines.append(f"用量警告：{error}")
    return "\n".join(lines)


def format_health(data: dict[str, Any]) -> str:
    collector = data.get("collector", {})
    lines = [
        f"成本中心健康：{data.get('status')}｜采集器 fresh={str(collector.get('fresh')).lower()}｜"
        f"as_of={collector.get('as_of') or '未知'}｜age={collector.get('age_seconds')}s",
        f"state.db：{data.get('database', {}).get('status')}（{data.get('database', {}).get('mode')}）",
    ]
    for error in data.get("errors", []):
        lines.append(f"错误：{error}")
    return "\n".join(lines)


def format_cost_summary(overview_data: dict[str, Any], spend_data: dict[str, Any]) -> str:
    return format_overview(overview_data) + "\n\n" + format_spend(spend_data)


def json_text(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


# ---- plugin settings: config.yaml -> plugins.entries.quota-router.settings.<key> ----

def plugin_settings() -> dict:
    """读取 plugin.yaml config_schema 声明的用户配置（只读，失败返回空字典）。"""
    try:
        from hermes_cli.config import load_config_readonly
        cfg = load_config_readonly()
    except Exception:  # noqa: BLE001
        return {}
    node = cfg
    for seg in ("plugins", "entries", "quota-router", "settings"):
        node = node.get(seg) if isinstance(node, dict) else None
    return dict(node) if isinstance(node, dict) else {}
