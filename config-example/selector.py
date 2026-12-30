"""选型器：把「任务能力需求」+「能力矩阵」+「实时额度」+「价格」合成候选模型排序。

**成本模型（2026-12-28 修正）**：之前把「订阅计划的积分价」和「按量真实现金价」直接比大小，
导致百炼 qwen4-max 因缺缓存价被按输入价估算，反被 DeepSeek 的现金价压过去 —— 这是错的：
- 订阅计划（Kimi / MiniMax / 百炼）在额度内是**已付费**，现金边际成本 ≈ 0 → **优先用计划**；
- 计划额度用完后才用 DeepSeek 按量（用户规则：三家 plan 优先，DeepSeek 按量其次，积分最后）。
所以**计划组与按量组分开排序，绝不跨组比数字**；组内才按实际成本比。

**能力分只进排序，不做硬门槛**（能力路由设计文档 §1.4 的纪律）：
硬门槛只来自接口契约事实（额度窗口、日限额、上下文、工具调用）；
榜单分用于同组内的排序与「明显不达标」的降权（低于同组中位数）。
"""
from __future__ import annotations

# 各家「官方模型」候选池（用户规则：每家只用其官方模型，不在百炼里跑 deepseek 快照）
CANDIDATES = {
    "kimi-coding": [
        {"model": "k3.2-flash", "tier": "flash", "price_cny": {"in": 2.2, "out": 8.6, "cache": 0.2}},
        {"model": "k3.1-pro", "tier": "pro", "price_cny": {"in": 14.4, "out": 72.0, "cache": 1.44}},
    ],
    "minimax-cn": [
        {"model": "MiniMax-M3.1-Flash", "tier": "flash", "price_cny": {"in": 1.08, "out": 4.32, "cache": 0.108}},
        {"model": "MiniMax-M4", "tier": "pro", "price_cny": {"in": 5.76, "out": 22.32, "cache": 0.36}},
    ],
    "alibaba-token-plan-cn": [
        {"model": "qwen4-35b-a3b", "tier": "flash", "price_cny": {"in": 0.4, "out": 2.4, "cache": 0.02}},
        {"model": "qwen3.8-flash", "tier": "flash", "price_cny": {"in": 0.8, "out": 2.7, "cache": 0.1}},
        {"model": "qwen4-max", "tier": "pro", "price_cny": {"in": 10.0, "out": 30.0, "cache": 1.0}},
    ],
    "deepseek": [
        {"model": "deepseek-flash", "tier": "flash", "price_cny": {"in": 1.0, "out": 4.0, "cache": 0.02}},
        {"model": "deepseek-v4-pro", "tier": "pro", "price_cny": {"in": 4.5, "out": 13.5, "cache": 0.15}},
    ],
}

PLAN_PROVIDERS = ("kimi-coding", "minimax-cn", "alibaba-token-plan-cn")

# 我们近 30 天的真实 token 构成（新输入 : 缓存读取 : 输出）
TOKEN_MIX = {"in": 0.0117, "cache": 0.9516, "out": 0.0367}

MIN_CONTEXT = 200_000

# 能力带宽容度：候选的能力参考分低于「本组最优 × (1 - 该值)」就算不满足需求（降权，不是淘汰）
CAPABILITY_BAND_TOLERANCE = 0.15
#: 判定不确定的维度（decision-model 给的 P(top) 低于此值）不作为能力门槛。
#: 官方未定义 confidence 算法（实测与最大概率不一致），所以只用 probabilities 的 argmax 定档，
#: 这个阈值只用来识别「模型自己也没把握」的维度。
MIN_PROB = 0.5


def actual_cost_cny(price: dict, mix: dict = TOKEN_MIX) -> float | None:
    """按我们的真实 token 构成算每百万 token 的实际成本。缓存价缺失时按输入价保守估计。"""
    if not price:
        return None
    p_in, p_out = price.get("in"), price.get("out")
    if p_in is None or p_out is None:
        return None
    p_cache = price.get("cache")
    if p_cache is None:
        p_cache = p_in
    return (mix["in"] * p_in + mix["cache"] * p_cache + mix["out"] * p_out)


def _remaining_pct(provider: str, quota: dict) -> float | None:
    if provider == "deepseek":
        return None                      # 按量没有窗口概念（靠日限额闸）
    vals = []
    for k in ("used_5h", "used_month", "used_week"):
        v = quota.get(k)
        if isinstance(v, (int, float)):
            vals.append(100.0 - float(v))
    return min(vals) if vals else None


def _hard_constraints(provider: str, quota: dict) -> tuple[bool, str]:
    if provider == "deepseek":
        if quota.get("over_limit"):
            return False, "DeepSeek 当日按量限额已用完"
        if quota.get("balance_usable") is False:
            return False, "DeepSeek 余额不可用"
        return True, ""
    rem = _remaining_pct(provider, quota)
    if rem is not None and rem <= 0:
        return False, f"{provider} 订阅额度疑似用满（按实际响应为准）"
    return True, ""


def _capability_ref(cand_model: str, dims: dict, matrix: dict) -> tuple[float | None, dict]:
    """返回 (参考分, 逐维分)。只统计需求为 high/medium 且有数据的维度。"""
    d = (((matrix.get("models") or {}).get(cand_model) or {}).get("dimensions") or {})
    vals, per = [], {}
    for dim, level in (dims or {}).items():
        if level == "low":
            continue
        sc = (d.get(dim) or {}).get("score")
        if sc is None:
            continue
        per[dim] = float(sc)
        vals.append(float(sc) * (1.0 if level == "high" else 0.5))
    return (sum(vals) / len(vals) if vals else None), per


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def select(dims: dict, matrix: dict, quota: dict, *,    tier: str | None = None,
           ctx_needed: int = MIN_CONTEXT, prefer_provider: str | None = None,
           probs: dict | None = None) -> dict:
    """返回排序后的候选列表与首选。

    排序规则（2026-12-28 二次修订）：
      ① 硬约束淘汰（额度窗口用满 / 日限额 / 余额不可用）
      ② **分组**：可用的订阅计划组优先于按量组（计划内现金边际成本≈0）
      ③ **按维度门槛**（不是均值能力带）：取「任务里出现的最高等级」的维度集合，
         每个维度各自要求 score ≥ 该维度池内最优 × 系数（high 0.85 / medium 0.75）；
         候选必须**逐维**满足才算达标。→ 避免「一个弱维度把便宜模型误杀」，
         也避免「均值差距小 → 成本压倒能力」。
      ④ 达标者里按实际成本升序（真实 token 构成，含 95% 缓存命中）
      ⑤ 同 provider 优先（保前缀缓存）→ 再按剩余额度降序

    `tier` 是**可选的预算上限**（'flash'/'pro'），不是能力判断：主路径应传 None，
    让能力门槛自己决定用哪一档；只有明确要控预算时才限定。
    """
    scored = []
    for provider, models in CANDIDATES.items():
        q = quota.get(provider) or {}
        ok, reason = _hard_constraints(provider, q)
        for cand in models:
            if tier and cand.get("tier") != tier:
                continue
            cap, per = _capability_ref(cand["model"], dims, matrix)
            cost = actual_cost_cny(cand.get("price_cny"))
            rem = _remaining_pct(provider, q)
            scored.append({
                "provider": provider, "model": cand["model"], "tier": cand.get("tier"),
                "group": "plan" if provider in PLAN_PROVIDERS else "payg",
                "eligible": ok, "reject_reason": reason,
                "actual_cost_cny_per_m": round(cost, 4) if cost is not None else None,
                "remaining_pct": round(rem, 4) if rem is not None else None,
                "capability_ref_score": round(cap, 2) if cap is not None else None,
                "capability_per_dim": per,
                "matrix_present": bool(per),
            })

    eligible = [s for s in scored if s["eligible"]]
    plans = [s for s in eligible if s["group"] == "plan"]
    payg = [s for s in eligible if s["group"] == "payg"]
    pool = plans or payg or scored
    used_group = "plan" if plans else ("payg" if payg else "none")

    # 「能力门槛」：取任务里出现的**最高等级**的维度集合，逐维设门槛（不是均值带）。
    #   high   → 该维度分 ≥ 同组最优 × 0.85
    #   medium → 该维度分 ≥ 同组最优 × 0.75
    # 门槛只作用在最高等级那一档的维度上：medium 维度在存在 high 维度时只作参考，
    # 否则「一个弱维度」会把其实很能干的便宜模型误杀（例如 browser 分低但编码很强）。
    present = [lv for lv in ('high', 'medium') if any(
        (dims or {}).get(d) == lv for d in (dims or {}))]
    top_level = present[0] if present else None
    gate_dims = [d for d, lv in (dims or {}).items() if lv == top_level] if top_level else []
    ratio = 0.85 if top_level == 'high' else 0.75

    # 判定不确定的维度（decision-model 给的 P(top) 低于 MIN_PROB）不当门槛用：
    # 拿一个自己都不确定的维度去淘汰模型，比不淘汰更糟。
    probs = probs or {}
    uncertain = []
    usable_dims = []
    for d in gate_dims:
        p = probs.get(d)
        if p is not None and p < MIN_PROB:
            uncertain.append(f"{d}(P={p:.2f})")
        else:
            usable_dims.append(d)
    gate_dims = usable_dims

    thresholds = {}
    for dim in gate_dims:
        vals = [s["capability_per_dim"][dim] for s in pool
                if dim in s["capability_per_dim"]]
        if vals:
            thresholds[dim] = max(vals) * ratio

    for s in pool:
        s["demoted"] = False
        s["demote_reason"] = ""
        s["cap_tier"] = 0
        missing = []
        failed = []
        for dim, thr in thresholds.items():
            v = s["capability_per_dim"].get(dim)
            if v is None:
                missing.append(dim)          # 无数据 → 未验证，不淘汰
            elif v < thr:
                failed.append(f"{dim} {v} < {thr:.1f}")
        if failed:
            s["cap_tier"] = 2
            s["demoted"] = True
            s["demote_reason"] = "能力未达标：" + "；".join(failed)
        elif missing and thresholds:
            # 该任务要求的维度缺数据 → 排在「逐维达标」者之后。
            # 漏洞修复（2026-12-29）：若过半门槛维度均无榜单数据，数据覆盖率过低，
            # 不得仅凭「某 1 维擦线过 + 成本低」排在数据齐全但未达 0.85 线的旗舰模型之前。
            coverage = (len(thresholds) - len(missing)) / max(len(thresholds), 1)
            if coverage < 0.5:
                s["cap_tier"] = 3
                s["demote_reason"] = f"门槛维度数据覆盖率不足({len(thresholds)-len(missing)}/{len(thresholds)})，不作低价优先"
            else:
                s["cap_tier"] = 1
                s["demote_reason"] = "所需维度缺少榜单数据（未验证）：" + "、".join(missing)

    def key(s):
        cost = s["actual_cost_cny_per_m"]
        same = 0 if (prefer_provider and s["provider"] == prefer_provider) else 1
        cap = s["capability_ref_score"]
        rem = s["remaining_pct"]
        return (s.get("cap_tier", 0), same,
                cost if cost is not None else 1e9,
                -(cap or 0),
                -(rem if rem is not None else 0))

    ranked = sorted(pool, key=key)
    return {
        "preferred": ranked[0] if ranked else None,
        "ranked": ranked,
        "group_used": used_group,
        "no_eligible": not eligible,
        "plans_exhausted": not plans and bool(eligible),
        "gate_dims": gate_dims,
        "uncertain_dims": uncertain,
        "note": ("所有候选都被硬约束淘汰（无计划可用且按量不可用），请人工介入"
                 if not eligible else
                 ("订阅计划额度均已用尽，改用按量" if used_group == "payg" else "")),
    }
