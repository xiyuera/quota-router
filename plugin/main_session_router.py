"""主会话动态路由（零内省、纯公开接口实现）。

原理（遵循 llm-decision-routing 判据）：
- 代码管硬供给：黑名单、厂商额度耗尽、订阅优先（有订阅额度时按量池不进菜单）先过滤，
  再拼给 decision-model 的 choice 菜单。
- 判别模型管软判断：一次 System One 前向同时问 route_choice(choice) + difficulty(score) + need_pro(noul)。
- 概率定粘性：choice 想降到 flash 档但 P(need_pro) 仍高时不降；缓存还热（官方缓存时钟判定）不重评。
- 执行（用户选定方案 2：零内省）：
  * 目标与当前请求同 provider → llm_request 中间件返回 ReplaceRequest 当轮改模型名生效；
  * 目标跨 provider → 通过官方 RPC config.set 写会话模型覆盖（下一轮生效），本轮不强行改请求；
  * 超时/异常 → 保持原模型不动并记审计日志，绝不阻塞用户轮。
- 泛化：所有候选、价格、阈值、路径均从 JSON 配置读取（mtime 变化热加载，无需重启网关）。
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
import logging
import os
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

try:  # Hermes 宿主提供；独立运行/CI 无宿主时退回最小桩
    from hermes_sdk import HookContext
    from hermes_sdk.middleware import MiddlewareContext, ModelRequest, ReplaceRequest
    import hermes_sdk.hooks as hooks
    import hermes_sdk.middleware as mw
except Exception:  # noqa: BLE001
    class HookContext:  # type: ignore[no-redef]
        pass

    class MiddlewareContext:  # type: ignore[no-redef]
        pass

    class ModelRequest:  # type: ignore[no-redef]
        pass

    class ReplaceRequest:  # type: ignore[no-redef]
        def __init__(self, request=None, source=None, reason=None, **kw):
            self.request = request
            self.source = source
            self.reason = reason
            self.extra = kw

    class _Ns:
        pass

    hooks = _Ns()  # type: ignore[assignment]
    hooks.TurnInput = type("TurnInput", (), {})
    hooks.Compacted = type("Compacted", (), {})
    hooks.turn = _Ns()
    hooks.turn.before_start = "turn.before_start"
    hooks.session = _Ns()
    hooks.session.compacted = "session.compacted"
    mw = _Ns()  # type: ignore[assignment]
    mw.llm_request = "llm_request"

log = logging.getLogger("quota_router.main_session_router")

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False,
    "model": "decision-model",
    "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    "api_key_env": "ALIBABA_TOKEN_PLAN_CN_API_KEY",
    "timeout_seconds": 2.5,
    "need_pro_threshold": 0.8,
    "allow_cross_provider_next_turn": True,
    "respect_manual_switch": True,
    "skip_platforms": [],
    "trigger_on_first_turn": True,
    "trigger_on_cache_cold": True,
    "trigger_on_compaction": True,
    "plan_providers": ["kimi-coding", "minimax-cn", "alibaba-token-plan-cn"],
    "plan_first": True,
    "prefer_current_provider": True,
    "blacklist": ["qwen3.8-flash", "MiniMax-M3.1-Flash"],
    "state_db_path": os.path.join(hermes_home(), "state.db"),
    "state_json_path": os.path.join(state_dir(), "state.json"),
    "matrix_json_path": os.path.join(state_dir(), "capability", "matrix_public.json"),
    "decision_log_path": os.path.join(state_dir(), "main_router_decisions.jsonl"),
    # 默认示例候选池（在配置文件中可用 candidates 完整替换，或传价格/能力备注覆盖）
    "candidates": [
        {"provider": "kimi-coding", "model": "k3.2-flash", "tier": "flash"},
        {"provider": "kimi-coding", "model": "k3.1-pro", "tier": "pro"},
        {"provider": "minimax-cn", "model": "MiniMax-M4", "tier": "pro"},
        {"provider": "alibaba-token-plan-cn", "model": "qwen4-35b-a3b", "tier": "flash"},
        {"provider": "alibaba-token-plan-cn", "model": "qwen4-max", "tier": "pro"},
        {"provider": "alibaba-token-plan-cn", "model": "deepseek-v4.1-flash-1214", "tier": "flash"},
        {"provider": "alibaba-token-plan-cn", "model": "deepseek-v4-pro", "tier": "pro"},
        {"provider": "deepseek", "model": "deepseek-flash", "tier": "flash"},
        {"provider": "deepseek", "model": "deepseek-v4-pro", "tier": "pro"},
    ],
}

DEFAULT_CONFIG_PATHS = (
    os.path.join(hermes_home(), "quota-router-main-router.json"),
)

_LOCK = threading.Lock()
_CFG_CACHE: dict[str, Any] = {"path": None, "mtime_ns": -1, "data": None}
# 会话级状态
_SESSIONS: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------- config

def config_path() -> str:
    env = os.environ.get("QUOTA_ROUTER_MAIN_ROUTER_CONFIG")
    if env:
        return env
    for p in DEFAULT_CONFIG_PATHS:
        if Path(p).is_file():
            return p
    return DEFAULT_CONFIG_PATHS[0]


def load_config() -> dict[str, Any]:
    p = config_path()
    try:
        st = os.stat(p)
        mtime = st.st_mtime_ns
    except OSError:
        mtime = -1
    with _LOCK:
        if _CFG_CACHE["path"] == p and _CFG_CACHE["mtime_ns"] == mtime and _CFG_CACHE["data"] is not None:
            return _CFG_CACHE["data"]
    data = json.loads(json.dumps(DEFAULT_CONFIG))
    if mtime != -1:
        try:
            user = json.loads(Path(p).read_text())
            if isinstance(user, dict):
                data.update(user)
        except Exception as exc:
            log.warning("main_session_router config read failed (%s): %s", p, type(exc).__name__)
    with _LOCK:
        _CFG_CACHE.update({"path": p, "mtime_ns": mtime, "data": data})
    return data


# ---------------------------------------------------------------- helpers

def _api_key(cfg: dict[str, Any]) -> str:
    env_name = cfg.get("api_key_env") or "ALIBABA_TOKEN_PLAN_CN_API_KEY"
    key = os.environ.get(env_name)
    if key:
        return key
    # 兜底读 /opt/data/.env（网关进程若未把 .env 全量 export 到 os.environ）
    for p in (os.path.join(hermes_home(), ".env"),):
        try:
            for line in Path(p).read_text().splitlines():
                if line.startswith(env_name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def _read_quota(cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        raw = json.loads(Path(cfg["state_json_path"]).read_text())
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _provider_exhausted(prov: str, raw_state: dict[str, Any]) -> bool:
    """从 state.json 判断厂商订阅窗口是否已耗尽。格式宽容，读不到就视为未耗尽（不误杀）。"""
    provs = raw_state.get("providers") if isinstance(raw_state.get("providers"), dict) else raw_state
    entry = provs.get(prov) if isinstance(provs, dict) else None
    if not isinstance(entry, dict):
        return False
    for k in ("exhausted", "plan_exhausted"):
        if entry.get(k) is True:
            return True
    for wk in ("5h", "week", "month"):
        w = entry.get(wk)
        if isinstance(w, dict):
            rem = w.get("remaining_pct")
            if isinstance(rem, (int, float)) and rem <= 0:
                return True
            used = w.get("used_pct")
            if isinstance(used, (int, float)) and used >= 100:
                return True
    return False


def _matrix_scores(cfg: dict[str, Any]) -> dict[str, dict[str, float]]:
    try:
        m = json.loads(Path(cfg["matrix_json_path"]).read_text())
        out: dict[str, dict[str, float]] = {}
        for mid, mv in ((m.get("models") or {}).items()):
            dims = (mv or {}).get("dimensions") or {}
            out[mid] = {d: round(float(v["score"]), 1) for d, v in dims.items()
                        if isinstance(v, dict) and v.get("score") is not None}
        return out
    except Exception:
        return {}


def filter_supply(cfg: dict[str, Any], quota: dict[str, Any]) -> list[dict[str, Any]]:
    """代码管硬供给：黑名单 + 耗尽厂商剔除 + plan_first 池分组。返回可供模型选择的候选列表。"""
    bl = set(cfg.get("blacklist") or [])
    plan_provs = set(cfg.get("plan_providers") or [])
    alive, plans, paygs = [], [], []
    for c in cfg.get("candidates") or []:
        prov, model = c.get("provider"), c.get("model")
        if not prov or not model or model in bl:
            continue
        if _provider_exhausted(prov, quota):
            continue
        item = dict(c)
        item["group"] = "plan" if prov in plan_provs else "payg"
        alive.append(item)
        (plans if item["group"] == "plan" else paygs).append(item)
    if cfg.get("plan_first", True) and plans:
        return plans
    return alive or paygs


def _percentile_scores(scores_by_model: dict[str, dict[str, float | None]]) -> dict[str, dict[str, float | None]]:
    models = list(scores_by_model)
    dims: set[str] = set()
    for row in scores_by_model.values():
        for k, v in (row or {}).items():
            if v is not None:
                dims.add(k)
    out: dict[str, dict[str, float | None]] = {m: {} for m in models}
    for dim in dims:
        vals = sorted((float(scores_by_model[m][dim]), m) for m in models
                      if (scores_by_model.get(m) or {}).get(dim) is not None)
        n = len(vals)
        rank: dict[str, float] = {}
        i = 0
        while i < n:
            j = i
            while j + 1 < n and vals[j + 1][0] == vals[i][0]:
                j += 1
            avg_rank = (i + 1 + j + 1) / 2.0
            for t2 in range(i, j + 1):
                rank[vals[t2][1]] = avg_rank
            i = j + 1
        for m in models:
            if (scores_by_model.get(m) or {}).get(dim) is None:
                out[m][dim] = None
            elif n == 1:
                out[m][dim] = 100.0
            else:
                out[m][dim] = round((rank[m] - 1) / (n - 1) * 100.0, 1)
    return out


def build_payload(task_text: str, candidates: list[dict[str, Any]], quota: dict[str, Any], cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    from datetime import datetime
    now = datetime.now()
    hour = now.hour
    ds_peak = now.weekday() < 5 and (9 <= hour < 12 or 14 <= hour < 18)
    night_bl = hour >= 22 or hour < 8
    period = (f"当前时间 {now.strftime('%Y-%m-%d %H:%M')}；"
              f"DeepSeek 按量当前{'峰时原价' if ds_peak else '谷时5折'}；"
              f"百炼套餐当前{'夜间折扣时段' if night_bl else '非夜间折扣时段'}。")

    scores = _matrix_scores(cfg)
    pct = _percentile_scores({c["model"]: (scores.get(c["model"]) or {}) for c in candidates})
    criteria: dict[str, str] = {}
    for c in candidates:
        prov, model = c["provider"], c["model"]
        tier_cn = "Pro旗舰档" if c.get("tier") == "pro" else "Flash轻量档"
        sc = {k: v for k, v in (pct.get(model) or {}).items() if v is not None}
        if not sc:
            sc = scores.get(model) or c.get("capability_scores") or {}
        price = c.get("price") or {}
        mult = 0.5 if (prov == "deepseek" and not ds_peak) else (0.4 if prov == "alibaba-token-plan-cn" and night_bl else 1.0)
        price_str = ""
        if price:
            price_str = (f"；当前时段参考价(元/百万token)：输入{round(price['in']*mult, 3)}"
                         f"/输出{round(price['out']*mult, 3)}")
        note = c.get("note") or ""
        criteria[f"{prov}/{model}"] = (
            f"{tier_cn}；厂商计费类别={'包月订阅内' if c.get('group') == 'plan' else '按量付费'}；"
            f"能力分（当前候选池内百分位 0-100，100=该维最强，缺分=未公开）：{json.dumps(sc, ensure_ascii=False)}{price_str}。{note}"
        )

    state = (
        f"用户任务：{task_text}\n\n"
        f"【时段信息】{period}\n"
        "【能力维度释义】分数已换算为当前候选池内百分位（0-100，越高越强），可直接横向比较；缺分=该榜未覆盖该模型（判断时忽略该维）。"
        "aa_briefcase=知识工作多步交付；automation_bench=工具/API 流程自动化；gdp_pdf=长 PDF 专业文档推理；"
        "frontier_code=真实代码仓库改动；terminal_bench=终端命令行任务；tb_science=科研终端任务；"
        "frontier_physics=物理理论科研；omniscience=知识准确与反幻觉事实问答；hle_diamond=高难跨学科推理；"
        "webdev=前端网页构建与界面设计（LMArena WebDev 人类盲投）；design=网站设计（DesignArena 人类盲投）；"
        "cn=中文通用能力（SuperCLUE，权重低，仅作次要参考）。\n"
        "【供给说明】以下候选已通过硬供给筛选（黑名单、额度耗尽厂商已剔除；"
        "若按订阅优先策略开启，菜单内全部为包月订阅内模型，请专注模型能力与任务匹配度）。"
    )
    questions = {
        "route_choice": {
            "type": "choice",
            "instructions": "为上面的用户任务选出能力最匹配、性价比最高的一款模型。难任务务必选 Pro 旗舰档，简单日常任务选 Flash 轻量档即可。同档位内（例如都是 Flash 轻量档）能力差异不大时，必须优先选参考价更低的；简单任务即便某模型分数略高，也不要为小幅能力提升多付一倍以上价格，直接选能胜任的最便宜候选。",
            "criteria": criteria,
        },
        "difficulty": {
            "type": "score",
            "instructions": "评估该用户任务本身的整体执行难度",
            "criteria": ["极简单（闲聊/单句改写）", "简单（常识问答/单步操作）", "中等（常规分析/常规编码）",
                         "困难（深度推理/复杂工程/多源调研）", "极难（前沿算法/严密证明/复杂系统设计）"],
        },
        "need_pro": {
            "type": "noul",
            "instructions": "这个任务如果交给轻量 Flash 档模型来做，是否会明显质量不够或容易出错，从而更需要 Pro/旗舰档模型？",
            "criteria": {"true": "是，需要 Pro 档", "false": "否，Flash 档足够"},
        },
    }
    return {"model": cfg.get("model") or "decision-model", "state": state, "questions": questions}, {}


def call_decision_model(payload: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    key = _api_key(cfg)
    if not key:
        raise RuntimeError("decision model api key missing")
    url = str(cfg.get("base_url") or DEFAULT_CONFIG["base_url"]).rstrip("/") + "/systemone"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=float(cfg.get("timeout_seconds") or 2.5)) as r:
        d = json.loads(r.read())
    ans = d.get("answers") or {}
    rc = ans.get("route_choice") or {}
    diff = ans.get("difficulty") or {}
    np_a = ans.get("need_pro") or {}
    probs = rc.get("probabilities") or {}
    s_p = sorted(probs.items(), key=lambda kv: -kv[1])
    margin = round(s_p[0][1] - s_p[1][1], 4) if len(s_p) > 1 else None
    return {
        "ok": True,
        "choice": rc.get("choice"),
        "confidence": rc.get("confidence"),
        "top_prob": round(max(probs.values()), 4) if probs else None,
        "margin": margin,
        "difficulty": round(float(diff["score"]), 3) if diff.get("score") is not None else None,
        "need_pro": round(float(np_a["noul"]), 4) if np_a.get("noul") is not None else None,
        "latency_ms": d.get("latency_ms"),
        "input_tokens": (d.get("usage") or {}).get("input_tokens"),
    }


# ---------------------------------------------------------------- cache clock & state

def cache_is_warm(cfg: dict[str, Any], session_id: str) -> bool | None:
    """只读 state.db 的 prompt_cache_clock 判断缓存是否仍热。True=确定热, False=确定冷/不热, None=未知。"""
    db_path = cfg.get("state_db_path") or ""
    if not db_path or not os.path.exists(db_path):
        return None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1.0)
        try:
            row = con.execute("select prompt_cache_clock, runtime_generation from sessions where id = ?",
                              (session_id,)).fetchone()
        finally:
            con.close()
        if not row or not row[0]:
            return None
        raw_clock = row[0]
        gen = row[1]
        from agent.prompt_cache_clock import stored_cache_window, cache_certainly_cold, cache_certainly_warm
        win = stored_cache_window(raw_clock, session_id=session_id, generation=gen)
        if not isinstance(win, dict):
            return None
        if cache_certainly_warm(win):
            return True
        if cache_certainly_cold(win):
            return False
        return None
    except Exception as exc:
        log.debug("cache_is_warm fallback unknown for %s: %s", session_id, type(exc).__name__)
        return None


def _audit(cfg: dict[str, Any], rec: dict[str, Any]) -> None:
    path = cfg.get("decision_log_path")
    if not path:
        return
    rec = dict(rec, ts=round(time.time(), 3))
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _parse_choice(choice: str | None, candidates: list[dict[str, Any]]) -> tuple[str | None, str | None, str | None]:
    if not choice:
        return None, None, None
    for c in candidates:
        if f"{c['provider']}/{c['model']}" == choice or c["model"] == choice:
            return c["provider"], c["model"], c.get("tier")
    if "/" in choice:
        prov, model = choice.split("/", 1)
        return prov, model, None
    return None, choice, None


# ---------------------------------------------------------------- core decision

def current_hint_from_db(cfg: dict[str, Any], session_id: str) -> dict[str, Any]:
    """从 state.db 只读推断当前会话的 provider/model（无内省）。

    来源优先级：model_config.gateway_runtime（resume 实际恢复的 route）→
    model_config._context_route → model_config.provider → prompt_cache_clock.route。
    返回 {"provider": str|None, "model": str|None, "error": str|None}。
    """
    db_path = cfg.get("state_db_path") or ""
    out: dict[str, Any] = {"provider": None, "model": None, "error": None}
    if not db_path or not os.path.exists(db_path):
        out["error"] = "state_db_path missing"
        return out
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=3.0)
        try:
            con.execute("pragma busy_timeout=3000")
            row = con.execute(
                "select model, model_config, prompt_cache_clock from sessions where id = ?",
                (session_id,),
            ).fetchone()
        finally:
            con.close()
        if not row:
            return out
        model_col, raw_mc, raw_clock = row
        mc: dict[str, Any] = {}
        if isinstance(raw_mc, str) and raw_mc:
            try:
                parsed = json.loads(raw_mc)
                if isinstance(parsed, dict):
                    mc = parsed
            except Exception:
                pass
        elif isinstance(raw_mc, dict):
            mc = raw_mc
        gr = mc.get("gateway_runtime") if isinstance(mc.get("gateway_runtime"), dict) else {}
        cr = mc.get("_context_route") if isinstance(mc.get("_context_route"), dict) else {}
        clk: dict[str, Any] = {}
        if isinstance(raw_clock, str) and raw_clock:
            try:
                parsed = json.loads(raw_clock)
                if isinstance(parsed, dict):
                    clk = parsed
            except Exception:
                pass
        elif isinstance(raw_clock, dict):
            clk = raw_clock
        route = clk.get("route") or []
        c_route_prov = route[0] if isinstance(route, list) and route and isinstance(route[0], str) else None
        c_route_model = route[2] if isinstance(route, list) and len(route) > 2 and isinstance(route[2], str) else None
        prov = (gr.get("provider") or cr.get("provider") or mc.get("provider")
                or c_route_prov)
        model = (gr.get("model") or cr.get("model") or model_col or c_route_model)
        out["provider"] = str(prov).strip() if prov else None
        out["model"] = str(model).strip() if model else None
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return out


def current_provider_from_clock(cfg: dict[str, Any], session_id: str) -> str | None:
    """兼容旧调用：返回当前 provider（优先 gateway_runtime，其次缓存时钟）。"""
    return current_hint_from_db(cfg, session_id).get("provider")


def decide_for_turn(session_id: str, user_message: Any, reason: str, cfg: dict[str, Any],
                    current_model: str | None = None, current_provider: str | None = None) -> dict[str, Any] | None:
    """跑一次评估并把结论写进 _SESSIONS[session_id]['next_turn'] 供 llm_request 中间件消费。"""
    text = user_message if isinstance(user_message, str) else json.dumps(user_message, ensure_ascii=False)
    text = (text or "").strip()
    if not text:
        return None
    text = text[:8000]

    quota = _read_quota(cfg)
    candidates = filter_supply(cfg, quota)
    if not candidates:
        return None
    cur_model, cur_prov = current_model, current_provider
    hint_err = None
    if not cur_prov or not cur_model:
        hint = current_hint_from_db(cfg, session_id)
        cur_prov = cur_prov or hint.get("provider")
        cur_model = cur_model or hint.get("model")
        hint_err = hint.get("error")
    if not cur_prov and cur_model:
        cur_prov = next((c["provider"] for c in (cfg.get("candidates") or [])
                         if c.get("model") == cur_model), None)
    # 优先当前 provider 内切档：同厂目标可由 llm_request 中间件当轮直接生效，避免跨厂缓存重冷与延迟
    menu = candidates
    if cfg.get("prefer_current_provider", True) and cur_prov:
        in_prov = [c for c in candidates if c["provider"] == cur_prov]
        if in_prov:
            menu = in_prov

    warm = cache_is_warm(cfg, session_id)
    payload, _ = build_payload(text, menu, quota, cfg)
    try:
        res = call_decision_model(payload, cfg)
    except Exception as exc:
        _audit(cfg, {"session_id": session_id, "trigger": reason, "action": "error_keep_current",
                     "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return None

    if not res.get("ok"):
        return None
    prov, model, tier = _parse_choice(res.get("choice"), candidates)
    if not model:
        _audit(cfg, {"session_id": session_id, "trigger": reason, "action": "no_valid_choice", "raw": res.get("choice")})
        return None

    need_pro = res.get("need_pro")
    # 概率护栏：choice 选了 flash 档，但 P(need_pro) >= 阈值 → 改选候选池里第一个 Pro 档（如果有）
    if tier == "flash" and need_pro is not None and need_pro >= float(cfg.get("need_pro_threshold") or 0.8):
        pro_c = next((c for c in menu if c.get("tier") == "pro"), None)
        if pro_c:
            prov, model, tier = pro_c["provider"], pro_c["model"], pro_c.get("tier")
            res["guardrail"] = "override_to_pro_by_high_need_pro"

    # 成本护栏：低 need_pro 的简单任务，在 Flash 档内改选「最便宜且能力不低于同档最强 60%」的候选
    cheap_thr = float(cfg.get("cheap_flash_need_pro_threshold") or 0.5)
    if tier == "flash" and need_pro is not None and need_pro < cheap_thr:
        scores = _matrix_scores(cfg)

        def _aa_strength(c: dict[str, Any]) -> float | None:
            dims = scores.get(c["model"]) or {}
            vals = [float(v) for k, v in dims.items() if k not in ("webdev", "design") and float(v) <= 100]
            return (sum(vals) / len(vals)) if vals else None

        flash = [c for c in menu if c.get("tier") == "flash" and isinstance(c.get("price"), dict)]
        strengths = {id(c): _aa_strength(c) for c in flash}
        known = [v for v in strengths.values() if v is not None]
        best = max(known) if known else None
        ok = [c for c in flash if best is None or strengths[id(c)] is None or strengths[id(c)] >= 0.6 * best]
        if ok:
            cheapest = min(ok, key=lambda c: float(c["price"].get("in") or 0) + float(c["price"].get("out") or 0))
            if cheapest.get("model") != model or cheapest.get("provider") != prov:
                prov, model, tier = cheapest["provider"], cheapest["model"], cheapest.get("tier")
                res["guardrail"] = "override_to_cheapest_flash_by_low_need_pro"

    st = _SESSIONS.setdefault(session_id, {})
    prev_auto = st.get("last_auto_model")
    # 记录目标（供 llm_request 判定执行路径）
    st["pending"] = {
        "provider": prov, "model": model, "tier": tier,
        "need_pro": need_pro, "difficulty": res.get("difficulty"),
        "ts": time.time(), "applied": False, "reason": reason,
    }
    st["last_auto_model"] = model
    st["target"] = {"provider": prov, "model": model, "tier": tier, "ts": time.time()}
    st["eval_count"] = int(st.get("eval_count") or 0) + 1

    _audit(cfg, {
        "session_id": session_id, "trigger": reason, "action": "decided",
        "target_provider": prov, "target_model": model, "target_tier": tier,
        "choice": res.get("choice"), "guardrail": res.get("guardrail"),
        "need_pro": need_pro, "difficulty": res.get("difficulty"),
        "confidence": res.get("confidence"), "top_prob": res.get("top_prob"), "margin": res.get("margin"),
        "cache_warm": warm, "eval_ms": res.get("latency_ms"),
        "input_tokens": res.get("input_tokens"), "prev_auto": prev_auto,
        "current_model_hint": cur_model, "current_provider_hint": cur_prov,
        "hint_error": hint_err,
        "menu_size": len(menu),
        "menu_providers": sorted({str(c.get("provider")) for c in menu}),
        "prefer_current_provider": bool(cfg.get("prefer_current_provider", True)),
    })
    return {"provider": prov, "model": model, "tier": tier, "need_pro": need_pro}


# ---------------------------------------------------------------- hooks & middleware

def _on_turn_before_start(ctx: HookContext, ev: Any) -> None:
    cfg = load_config()
    if not cfg.get("enabled"):
        return
    sid = str(getattr(ev, "session_id", "") or "")
    if not sid:
        return
    platform = str(getattr(ev, "platform", "") or "")
    if platform and platform in set(cfg.get("skip_platforms") or []):
        return
    ev_model = getattr(ev, "model", None) or None

    is_first = bool(getattr(ev, "is_first_turn", False))
    st = _SESSIONS.setdefault(sid, {})

    if is_first and cfg.get("trigger_on_first_turn", True):
        decide_for_turn(sid, getattr(ev, "user_message", ""), "first_turn", cfg, current_model=ev_model)
        return

    if st.get("compacted_pending") and cfg.get("trigger_on_compaction", True):
        st["compacted_pending"] = False
        decide_for_turn(sid, getattr(ev, "user_message", ""), "post_compaction", cfg, current_model=ev_model)
        return

    if cfg.get("trigger_on_cache_cold", True) and not st.get("manual_locked"):
        warm = cache_is_warm(cfg, sid)
        last_eval = float(st.get("last_nonfirst_eval_ts") or 0.0)
        # 只有「确定缓存已冷」或「缓存状态未知且超过冷却间隔」才在非首轮重评；缓存热时零开销跳过
        should = (warm is False) or (warm is None and (time.time() - last_eval) > 1800)
        if should and (time.time() - last_eval) > 30:
            st["last_nonfirst_eval_ts"] = time.time()
            decide_for_turn(sid, getattr(ev, "user_message", ""), "cache_cold", cfg, current_model=ev_model)


def _on_session_compacted(ctx: HookContext, ev: Any) -> None:
    sid = str(getattr(ev, "session_id", "") or "")
    if sid and sid in _SESSIONS:
        _SESSIONS[sid]["compacted_pending"] = True
    elif sid:
        _SESSIONS[sid] = {"compacted_pending": True}


def _write_cross_provider_override(session_id: str, provider: str, model: str) -> tuple[bool, str]:
    """跨 provider 写会话模型覆盖（下一轮生效）。

    通过官方唯一的 RPC 方法注册缝（tui_gateway.server 的方法表，即 register_method 的目的地）
    调用公开方法 config.set，等同于在进程内发一次标准 JSON-RPC 请求：由官方 handler 自己查找会话、
    更新 model_override 并做持久化与跨进程同步。不接触任何 agent 实例、不做调用栈/GC 内省。
    失败返回 (False, 原因)，由调用方决定保持当前模型。
    """
    try:
        from tui_gateway import server as tui_server
        methods = getattr(tui_server, "_methods", None)
        target = methods.get("config.set") if isinstance(methods, dict) else None
        if not callable(target):
            return False, "official RPC config.set not registered"
        raw = f"{provider}/{model}"
        # config.set 以网关内部会话字典的 key（session_key）为索引，而 hook 给出的是外部 session_id；先做映射
        rpc_sid = session_id
        try:
            from tui_gateway import methods_config_set as mcs
            sess_map = getattr(mcs, "_sessions", None)
            if isinstance(sess_map, dict) and session_id not in sess_map:
                for k, s in sess_map.items():
                    if isinstance(s, dict) and session_id in (s.get("session_id"), s.get("external_session_id")):
                        rpc_sid = k
                        break
        except Exception:
            pass
        out = target("quota-router-main-router", {"session_id": rpc_sid, "key": "model", "value": raw})
        if isinstance(out, dict) and isinstance(out.get("error"), dict):
            return False, str(out["error"])[:160]
        return True, "ok"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:160]}"


def _mw_llm_request(ctx: MiddlewareContext, ev: ModelRequest) -> ReplaceRequest | None:
    cfg = load_config()
    if not cfg.get("enabled"):
        return None
    sid = str(getattr(ev, "session_id", "") or "")
    if not sid:
        return None
    req_model = str(getattr(ev, "model", "") or "")
    req_provider = str(getattr(ev, "provider", "") or "")

    # 黑名单常驻兜底：Bot Chat 等每轮重置回默认模型的会话，只要当前请求模型在黑名单，
    # 就在同厂可用候选里当轮替换（优先该会话上次路由目标），避免只切一轮又回退。
    bl = set(cfg.get("blacklist") or [])
    if req_model and req_model in bl:
        with _LOCK:
            st_b = _SESSIONS.get(sid)
            last_t = dict(st_b.get("target") or {}) if st_b and isinstance(st_b.get("target"), dict) else {}
        quota_b = _read_quota(cfg)
        same_b = [c for c in filter_supply(cfg, quota_b) if c.get("provider") == req_provider] if req_provider else []
        pick = None
        if last_t.get("provider") == req_provider:
            pick = next((c for c in same_b if c["model"] == last_t.get("model")), None)
        if pick is None:
            pick = next((c for c in same_b if c["model"] != req_model), None)
        if pick is not None:
            raw_req = dict(getattr(ev, "request", None) or {})
            raw_req["model"] = pick["model"]
            _audit(cfg, {"session_id": sid, "action": "blacklist_forced_switch", "trigger": "blacklist",
                         "from": f"{req_provider}/{req_model}", "to": f"{req_provider}/{pick['model']}"})
            return ReplaceRequest(request=raw_req, source="quota-router-main-router",
                                  reason="blacklist_forced_switch")

    with _LOCK:
        st = _SESSIONS.get(sid)
        if not st or not st.get("pending"):
            return None
        pend = dict(st["pending"])
    age = time.time() - float(pend.get("ts") or 0)
    if age > 60 or pend.get("applied"):
        return None

    target_model = pend["model"]
    target_provider = pend["provider"]

    if target_model == req_model:
        st["pending"]["applied"] = True
        return None

    # 同 provider：纯公开 llm_request 中间件当轮替换模型名
    if not target_provider or target_provider == req_provider:
        st["pending"]["applied"] = True
        raw_req = dict(getattr(ev, "request", None) or {})
        if not raw_req or "messages" not in raw_req:
            # ev.request 若不是完整载荷则保守构造最小覆盖（Hermes 合并语义）
            new_req = dict(raw_req)
        else:
            new_req = raw_req
        new_req["model"] = target_model
        _audit(cfg, {"session_id": sid, "action": "switch_in_turn", "trigger": pend.get("reason"),
                     "from_model": req_model, "to_model": target_model, "provider": req_provider,
                     "need_pro": pend.get("need_pro")})
        return ReplaceRequest(request=new_req, source="quota-router-main-router", reason="main_session_route")

    # 跨 provider：下一轮生效（写会话 override），本轮保持原请求不改
    st["pending"]["applied"] = True
    if not cfg.get("allow_cross_provider_next_turn", True):
        return None
    ok, msg = _write_cross_provider_override(sid, target_provider, target_model)
    if not ok and cfg.get("prefer_current_provider", True) and req_provider:
        # Bot Chat / 不在网关内存的会话无法做跨厂 override：在当轮用 req_provider 同厂候选兜底
        quota = _read_quota(cfg)
        same = [c for c in filter_supply(cfg, quota) if c.get("provider") == req_provider]
        ptier = pend.get("tier")
        pick = (next((c for c in same if c.get("tier") == ptier and c["model"] != req_model), None)
                or next((c for c in same if c["model"] != req_model), None))
        if pick:
            raw_req = dict(getattr(ev, "request", None) or {})
            raw_req["model"] = pick["model"]
            _audit(cfg, {"session_id": sid, "action": "fallback_same_provider_in_turn",
                         "trigger": pend.get("reason"),
                         "from": f"{req_provider}/{req_model}", "to": f"{req_provider}/{pick['model']}",
                         "cross_fail_detail": str(msg)[:120]})
            return ReplaceRequest(request=raw_req, source="quota-router-main-router",
                                  reason="main_session_route_same_provider_fallback")
    _audit(cfg, {"session_id": sid, "action": "override_next_turn" if ok else "cross_provider_failed_keep",
                 "trigger": pend.get("reason"), "from": f"{req_provider}/{req_model}",
                 "to": f"{target_provider}/{target_model}", "detail": msg})
    return None


def register_on(plugin) -> None:
    """以新式公开 SDK 声明挂到成本中心插件的 Plugin 实例上。"""
    # 显式设置 __annotations__ 以满足 Plugin.middleware / Plugin.on 的参数注解严格校验
    h1 = _on_turn_before_start
    h1.__annotations__ = {"ctx": HookContext, "ev": hooks.TurnInput}
    h2 = _on_session_compacted
    h2.__annotations__ = {"ctx": HookContext, "ev": hooks.Compacted}
    m1 = _mw_llm_request

    # Plugin.on 检查 field.annotation in (Parameter.empty, event.event)
    h1.__annotations__["ev"] = hooks.TurnInput
    h2.__annotations__["ev"] = hooks.Compacted
    plugin.on(hooks.turn.before_start)(h1)
    plugin.on(hooks.session.compacted)(h2)
    # middleware 检查 field.annotation in (Parameter.empty, MiddlewareContext/ModelRequest)
    m1.__annotations__ = {"ctx": MiddlewareContext, "ev": ModelRequest}
    plugin.middleware(mw.llm_request)(m1)
