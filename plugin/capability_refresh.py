"""Artificial Analysis Intelligence Index v5.1.1 能力维度数据刷新（插件内自足）。

维度 = AA 官方 9 项评测（不再聚合）+ LMArena WebDev 1 项（webdev，前端/界面）：
  AA-Briefcase v1.1 / AutomationBench-AA v1.5 / GDP.pdf v1.1 / FrontierCode-AA 2.0 /
  Terminal-Bench 4.1 / Terminal-Bench-Science 0.1 / FrontierPhysics /
  AA-Omniscience v1.1（Accuracy 10% + Non-Hallucination 5% 加权）/ HLE-Diamond

数据源：https://artificialanalysis.ai/models/<slug> 页面 HTML 中的
  - "Artificial Analysis has evaluated ... on the following benchmarks." 列表（9 项评测原值）
  - "scores N on the Artificial Analysis Intelligence Index"（官方指数）
产物（同目录）：
  - aa_dimensions.json   成本中心"模型能力"展示数据
  - matrix_public.json   路由/选能矩阵（9 项评测维度）
触发：`refresh(force=True)`（UI 手动）或 CLI `--auto`（cron 每周兜底）；每次按 generated_at 判断新鲜度。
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
import os
import re
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

CAP_DIR = Path(os.environ.get("QUOTA_ROUTER_CAPABILITY_DIR") or os.path.join(state_dir(), "capability"))
AA_DIMENSIONS_PATH = CAP_DIR / "aa_dimensions.json"
MATRIX_PUBLIC_PATH = CAP_DIR / "matrix_public.json"
LAST_REFRESH_PATH = CAP_DIR / "last_refresh.json"

MODELS: dict[str, dict[str, str]] = {
    "kimi-k3.2-flash": {"slug": "kimi-k3-2-flash", "display_name": "Kimi K3.2 Flash", "provider": "kimi-coding", "api_model_id": "k3.2-flash"},
    "kimi-k3.1-pro": {"slug": "kimi-k3-1-pro", "display_name": "Kimi K3.1 Pro", "provider": "kimi-coding", "api_model_id": "k3.1-pro"},
    "minimax-m3.1-flash": {"slug": "minimax-m3-1-flash", "display_name": "MiniMax-M3.1-Flash", "provider": "minimax-cn", "api_model_id": "MiniMax-M3.1-Flash"},
    "minimax-m4": {"slug": "minimax-m4", "display_name": "MiniMax-M4", "provider": "minimax-cn", "api_model_id": "MiniMax-M4"},
    "qwen3.8-flash": {"slug": "qwen3-8-flash", "display_name": "Qwen3.8-Flash", "provider": "alibaba-token-plan-cn", "api_model_id": "qwen3.8-flash"},
    "qwen4-35b-a3b": {"slug": "qwen4-35b-a3b", "display_name": "Qwen4-35B-A3B", "provider": "alibaba-token-plan-cn", "api_model_id": "qwen4-35b-a3b"},
    "qwen4-max": {"slug": "qwen4-max", "display_name": "Qwen4 Max", "provider": "alibaba-token-plan-cn", "api_model_id": "qwen4-max"},
    "deepseek-v4.1-flash-1214": {"slug": "deepseek-v4-1-flash", "display_name": "DeepSeek V4.1 Flash", "provider": "deepseek", "api_model_id": "deepseek-flash"},
    "deepseek-v4-pro": {"slug": "deepseek-v4-pro", "display_name": "DeepSeek V4 Pro", "provider": "deepseek", "api_model_id": "deepseek-v4-pro"},
}

# 9 项评测 = 9 个维度（顺序与 AA 官方列表一致）
EVAL_DIMS: list[dict[str, Any]] = [
    {"key": "aa_briefcase", "label": "AA-Briefcase", "label_en": "AA-Briefcase v1.1", "weight_pct": 15,
     "category": "knowledge_work", "unit": "0-100",
     "desc": "Agentic knowledge work（Elo 按官方公式 clamp((Elo-500)/2000)×100 归一）"},
    {"key": "automation_bench", "label": "AutomationBench", "label_en": "AutomationBench-AA v1.5", "weight_pct": 5,
     "category": "knowledge_work", "unit": "0-100", "desc": "Agentic SaaS workflows（REST API 工具自动化）"},
    {"key": "gdp_pdf", "label": "GDP.pdf", "label_en": "GDP.pdf v1.1", "weight_pct": 5,
     "category": "knowledge_work", "unit": "0-100", "desc": "Professional document reasoning（长 PDF 专业问答）"},
    {"key": "frontier_code", "label": "FrontierCode", "label_en": "FrontierCode-AA 2.0", "weight_pct": 15,
     "category": "coding", "unit": "0-100", "desc": "Agentic software engineering in open-source repositories"},
    {"key": "terminal_bench", "label": "Terminal-Bench", "label_en": "Terminal-Bench 4.1", "weight_pct": 10,
     "category": "coding", "unit": "0-100", "desc": "Agentic coding & terminal use"},
    {"key": "tb_science", "label": "TB-Science", "label_en": "Terminal-Bench-Science 0.1", "weight_pct": 15,
     "category": "science", "unit": "0-100", "desc": "Agentic scientific research workflows in a terminal"},
    {"key": "frontier_physics", "label": "FrontierPhysics", "label_en": "FrontierPhysics", "weight_pct": 10,
     "category": "science", "unit": "0-100", "desc": "Agentic physics research"},
    {"key": "omniscience", "label": "Omniscience", "label_en": "AA-Omniscience v1.1", "weight_pct": 15,
     "category": "general", "unit": "0-100",
     "desc": "Knowledge accuracy（10%）+ Non-Hallucination Rate（5%）按 AA 官方权重加权"},
    {"key": "hle_diamond", "label": "HLE-Diamond", "label_en": "HLE-Diamond", "weight_pct": 10,
     "category": "general", "unit": "0-100", "desc": "Reasoning & knowledge"},
]
AA_DIM_KEYS = [d["key"] for d in EVAL_DIMS]

# LMArena WebDev（llmbenchmark.ai 转载的 LMArena WebDev 榜）：前端/界面维度（Elo，人类盲投）
# 2026-12-30 实测：主力模型 7/7 全覆盖（DesignArena 覆盖不全，已弃用）。
LMARENA_DIMS: list[dict[str, Any]] = [
    {"key": "webdev", "label": "WebDev", "label_en": "LMArena WebDev",
     "source": "LMArena WebDev", "unit": "Elo", "category": "design",
     "api_url": "https://llmbenchmark.ai/benchmarks/lmarena-webdev",
     "desc": "LMArena WebDev 人类盲投 Elo：同一提示下比较两个模型生成的网页，覆盖 HTML/React 等前端页面"},
]
LMARENA_MODEL_SLUGS: dict[str, list[str]] = {
    "kimi-k3.2-flash": ["kimi-k3-2-flash"],
    "kimi-k3.1-pro": ["kimi-k3-1-pro"],
    "minimax-m3.1-flash": ["minimax-minimax-m3-1-flash"],
    "minimax-m4": ["minimax-minimax-m4"],
    "qwen4-35b-a3b": ["qwen4-35b-a3b"],
    "qwen4-max": ["qwen4-max"],
    "deepseek-v4.1-flash-1214": ["deepseek-v4-1-flash-1214"],
    "deepseek-v4-pro": ["deepseek-v4-pro-0813", "deepseek-v4-pro"],
}
EXTRA_DIMS: list[dict[str, Any]] = [
    {"key": "cn", "label": "中文", "label_en": "SuperCLUE", "source": "SuperCLUE（DataLearner 收录）",
     "unit": "0-100", "category": "language", "weight_hint": "low",
     "api_url": "https://www.datalearner.com/benchmarks/superclue",
     "desc": "SuperCLUE 中文通用榜总分（0-100）；权重放低，仅作次要参考"},
    {"key": "design", "label": "设计", "label_en": "DesignArena Website", "source": "DesignArena",
     "unit": "Elo", "category": "design", "weight_hint": "medium",
     "api_url": "https://intelligence.ai/api/leaderboard?arenaType=models&category=website",
     "desc": "DesignArena 网站设计人类盲投 Elo（有分才填，无分留空）"},
]
EXTRA_DIM_KEYS = [d["key"] for d in EXTRA_DIMS]

SUPERCLUE_NAMES: dict[str, list[str]] = {
    "kimi-k3.2-flash": ["Kimi K3.2 Flash", "Kimi K3.2-Flash"],
    "kimi-k3.1-pro": ["Kimi K3.1 Pro"],
    "minimax-m4": ["MiniMax-M4", "MiniMax M4"],
    "qwen4-35b-a3b": ["Qwen4-35B-A3B"],
    "qwen4-max": ["Qwen4-Max"],
    "deepseek-v4.1-flash-1214": ["DeepSeek-V4.1-Flash"],
    "deepseek-v4-pro": ["DeepSeek V4 Pro", "DeepSeek-V4-Pro"],
}
DESIGN_ARENA_IDS: dict[str, list[str]] = {
    "kimi-k3.2-flash": ["kimi-k3.2-flash"],
    "kimi-k3.1-pro": ["kimi-k3.1-pro"],
    "minimax-m4": ["minimax-m4", "minimax-m4-highspeed"],
    "qwen4-35b-a3b": ["qwen4-35b-a3b"],
    "qwen4-max": ["qwen4-max"],
    "deepseek-v4.1-flash-1214": ["deepseek-v4-1-flash-1214"],
    "deepseek-v4-pro": ["deepseek-v4-pro"],
}


def parse_superclue(html: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for m in re.finditer(r'/ai-models/pretrained-models/[a-z0-9\-\.]+"[^>]*>\s*<span class="truncate font-medium">([^<]+)</span>', html):
        name = m.group(1).strip()
        tail = html[m.end(): m.end() + 1500]
        sm = re.search(r'tabular-nums[^>]*>(\d+(?:\.\d+)?)<', tail)
        if sm and name not in out:
            out[name] = float(sm.group(1))
    return out


def parse_design_arena(doc: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in (doc.get("data") if isinstance(doc, dict) else None) or []:
        mid = str(row.get("modelId") or "").lower()
        elo = row.get("elo")
        if mid and elo is not None:
            out[mid] = float(elo)
    return out


DIMENSIONS = EVAL_DIMS + LMARENA_DIMS + EXTRA_DIMS
DIM_KEYS = [d["key"] for d in DIMENSIONS]
DIM_BY_KEY = {d["key"]: d for d in DIMENSIONS}

# AA 基准原始标签 -> raw eval key（Omniscience 拆两个成分）
RAW_LABELS: dict[str, str] = {
    "AA-Briefcase v1.1": "aa_briefcase",
    "AutomationBench-AA v1.5": "automation_bench",
    "GDP.pdf v1.1": "gdp_pdf",
    "FrontierCode-AA 2.0": "frontier_code",
    "Terminal-Bench 4.1": "terminal_bench",
    "Terminal-Bench-Science 0.1": "tb_science",
    "FrontierPhysics": "frontier_physics",
    "AA-Omniscience v1.1 Accuracy": "omniscience_accuracy",
    "AA-Omniscience v1.1 Non-Hallucination Rate": "omniscience_non_hallucination",
    "HLE-Diamond": "hle_diamond",
}
RAW_KEYS = list(RAW_LABELS.values())

# 分类/展示用的类别元数据（仅供 UI 分组/提示，不作路由维度）
CATEGORIES = [
    {"key": "knowledge_work", "label": "知识工作", "key_dims": ["aa_briefcase", "automation_bench", "gdp_pdf"]},
    {"key": "coding", "label": "编程", "key_dims": ["frontier_code", "terminal_bench"]},
    {"key": "science", "label": "科学", "key_dims": ["tb_science", "frontier_physics"]},
    {"key": "general", "label": "通用", "key_dims": ["omniscience", "hle_diamond"]},
    {"key": "design", "label": "设计与前端（LMArena WebDev）", "key_dims": ["webdev"]},
]

ALIASES = {"kimi-k3.2-flash": "k3.2-flash", "kimi-k3.1-pro": "k3.1-pro",
           "minimax-m3.1-flash": "MiniMax-M3.1-Flash", "minimax-m4": "MiniMax-M4",
           "deepseek-v4.1-flash-1214": "deepseek-flash"}

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _http_get(url: str, timeout: float = 25.0, retries: int = 2) -> str:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch failed: {last}")


def _http_json(url: str, timeout: float = 25.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _num(v: str | None) -> float | None:
    if v is None:
        return None
    s = str(v).replace("%", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def elo_to_score(elo: float | None) -> float | None:
    if elo is None:
        return None
    return max(0.0, min(100.0, (elo - 500.0) / 2000.0 * 100.0))


def parse_model_html(html: str) -> dict[str, Any]:
    """解析 AA 模型页 -> {raw: {raw_key: float|None}, index_official: float|None}"""
    raw: dict[str, float | None] = {k: None for k in RAW_KEYS}
    m = re.search(r"has evaluated[^<]*on the following benchmarks\.?</p><ul[^>]*>(.*?)</ul>", html, re.S)
    if m:
        for li in re.findall(r"<li>(.*?)</li>", m.group(1)):
            mm = re.match(r"(.+?)\s*\(([-\d.,]+%?)\)\s*$", li.strip())
            if mm:
                key = RAW_LABELS.get(mm.group(1).strip())
                if key:
                    raw[key] = _num(mm.group(2))
    idx = None
    mi = re.search(r"scores (\d+(?:\.\d+)?) on the Artificial Analysis Intelligence Index", html)
    if mi:
        idx = _num(mi.group(1))
    return {"raw": raw, "index_official": idx}


def parse_lmarena_webdev(html: str) -> dict[str, float]:
    """解析 llmbenchmark.ai 的 LMArena WebDev 表格 -> {slug: Elo}。"""
    out: dict[str, float] = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        m = re.search(r'<a class="name" href="/models/([a-z0-9\-]+)"', row)
        if not m:
            continue
        sm = re.search(r'key-n">([\d,]+(?:\.\d+)?)</span>', row)
        if sm:
            try:
                out[m.group(1)] = float(sm.group(1).replace(",", ""))
            except ValueError:
                pass
    return out


def compute_record(mk: str, parsed: dict[str, Any], existing: dict[str, Any] | None = None,
                   site_scores: dict[str, float | None] | None = None) -> dict[str, Any]:
    info = MODELS[mk]
    raw = parsed.get("raw") or {}
    norm_raw = {k: (elo_to_score(raw.get(k)) if k == "aa_briefcase" else raw.get(k)) for k in RAW_KEYS}
    scores: dict[str, float | None] = {}
    for d in EVAL_DIMS:
        k = d["key"]
        if k == "omniscience":
            acc, nh = norm_raw.get("omniscience_accuracy"), norm_raw.get("omniscience_non_hallucination")
            scores[k] = round((10.0 * acc + 5.0 * nh) / 15.0, 2) if acc is not None and nh is not None else None
        else:
            scores[k] = round(norm_raw[k], 2) if norm_raw.get(k) is not None else None
    for d in LMARENA_DIMS + EXTRA_DIMS:
        scores[d["key"]] = (site_scores or {}).get(d["key"])
    index = None
    idx_src = None
    if all(scores.get(k) is not None for k in AA_DIM_KEYS):
        wsum = sum(DIM_BY_KEY[k]["weight_pct"] for k in AA_DIM_KEYS)
        index = round(sum(scores[k] * DIM_BY_KEY[k]["weight_pct"] for k in AA_DIM_KEYS) / wsum, 2)
        idx_src = "computed_from_official_weights"
    if index is None and parsed.get("index_official") is not None:
        index = round(float(parsed["index_official"]), 2)
        idx_src = "official"
    return {
        "key": mk,
        "display_name": info["display_name"],
        "provider": info["provider"],
        "api_model_id": info["api_model_id"],
        "source_url": f"https://artificialanalysis.ai/models/{info['slug']}",
        "scores": scores,
        "index": index,
        "index_source": idx_src,
        "index_official": parsed.get("index_official"),
        "evals": {k: {"raw": raw.get(k), "normalized": round(norm_raw[k], 2) if norm_raw.get(k) is not None else None}
                  for k in RAW_KEYS},
    }


def _atomic_write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _age_days(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return (datetime.now().astimezone() - dt).total_seconds() / 86400.0
    except Exception:  # noqa: BLE001
        return None


def load_dimensions() -> dict[str, Any]:
    """读 aa_dimensions.json（UI/API 只读）。"""
    try:
        if not AA_DIMENSIONS_PATH.is_file():
            return {"ok": False, "dimensions": [], "models": [],
                    "errors": [f"能力数据不存在：{AA_DIMENSIONS_PATH}（可点刷新或运行 capability_refresh.py）"]}
        doc = json.loads(AA_DIMENSIONS_PATH.read_text(encoding="utf-8"))
        out = dict(doc)
        out["ok"] = True
        out.setdefault("errors", [])
        lr = None
        if LAST_REFRESH_PATH.is_file():
            try:
                lr = json.loads(LAST_REFRESH_PATH.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                lr = None
        if lr:
            out["last_refresh"] = lr
        return out
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "dimensions": [], "models": [],
                "errors": [f"能力数据读取失败：{type(exc).__name__}: {exc}"]}


def _build_matrix(aa_doc: dict[str, Any], old_matrix: dict[str, Any]) -> dict[str, Any]:
    """由 aa_dimensions 重建 matrix_public.json（保留旧 limits/别名等）。"""
    new: dict[str, Any] = {}
    new["generated_at"] = aa_doc.get("generated_at")
    new["schema_note"] = "dimensions = Artificial Analysis Intelligence Index v5.1.1 individual evaluations (9 dims, no aggregation)."
    new["snapshot_dates"] = {
        "retrieved_at": aa_doc.get("snapshot_date") or str(aa_doc.get("snapshot_date") or "unknown"),
        "aa_intelligence_index": "v5.1.1",
    }
    new["sources"] = [
        {"name": "Artificial Analysis Intelligence Index v5.1.1 Methodology",
         "url": "https://artificialanalysis.ai/methodology/intelligence-benchmarking",
         "date": new["snapshot_dates"]["retrieved_at"], "kind": "third_party_methodology"},
    ]
    models = {}
    missing = []
    by_key = {m["key"]: m for m in aa_doc.get("models", [])}
    for mk, mo in by_key.items():
        dims = {}
        for d in DIMENSIONS:
            k = d["key"]
            score = (mo.get("scores") or {}).get(k)
            src_name = d.get("source") or "Artificial Analysis"
            unit = d.get("unit") or "0-100"
            if score is None:
                note = {"webdev": "LMArena WebDev 无该模型公开分", "cn": "SuperCLUE 暂无该模型公开分",
                        "design": "DesignArena 无该模型公开分"}.get(k, "AA 无该评测公开分")
                if k == "omniscience":
                    ev = mo.get("evals") or {}
                    lack = [x for x in ("omniscience_accuracy", "omniscience_non_hallucination")
                            if (ev.get(x) or {}).get("raw") is None]
                    note = "AA 无该评测公开分：缺 " + "、".join(lack)
                dims[k] = {"score": None, "scale": None, "source": None, "source_url": None,
                           "date": None, "confidence": "missing", "note": note}
                missing.append({"model": mk, "field": f"dimensions.{k}", "reason": note})
            else:
                dims[k] = {"score": score, "scale": unit, "source": src_name,
                           "source_url": d.get("api_url") or mo.get("source_url"),
                           "date": new["snapshot_dates"]["retrieved_at"],
                           "confidence": "third_party", "metric": d["label_en"]}
        entry = dict((old_matrix.get("models") or {}).get(mk, {}))
        entry["dimensions"] = dims
        models[mk] = entry
    # API 模型名别名（生产 selector / main_session_router 按候选模型名查找）
    for src, dst in ALIASES.items():
        if dst not in models and src in models:
            models[dst] = models[src]
    new["models"] = models
    new["missing"] = missing
    new["local_contract_tests"] = (old_matrix or {}).get("local_contract_tests", {})
    new["resolved"] = (old_matrix or {}).get("resolved", [])
    return new


def _refresh_days_from_settings() -> float:
    try:
        from hermes_cli.config import load_config_readonly
        cfg = load_config_readonly()
        node = cfg
        for seg in ("plugins", "entries", "quota-router", "settings"):
            node = node.get(seg) if isinstance(node, dict) else None
        v = node.get("capability_refresh_days") if isinstance(node, dict) else None
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    except Exception:  # noqa: BLE001
        pass
    return 7.0


def refresh(force: bool = False, max_age_days: float | None = None) -> dict[str, Any]:
    """抓 AA 模型页并更新两个产物。force=False 时按 generated_at 判断是否跳过。"""
    if max_age_days is None:
        max_age_days = _refresh_days_from_settings()
    old_doc: dict[str, Any] = {}
    if AA_DIMENSIONS_PATH.is_file():
        try:
            old_doc = json.loads(AA_DIMENSIONS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            old_doc = {}
    old_age = _age_days(old_doc.get("generated_at"))
    if not force and old_age is not None and old_age < max_age_days:
        return {"ok": True, "skipped": True, "reason": "fresh",
                "generated_at": old_doc.get("generated_at"), "age_days": round(old_age, 2)}

    old_models = {m.get("key"): m for m in (old_doc.get("models") or []) if isinstance(m, dict)}
    errors: list[str] = []
    updated: list[str] = []
    # LMArena WebDev（webdev 维度）：页面内 HTML 表格解析
    site_map: dict[str, dict[str, float]] = {}
    for d in LMARENA_DIMS:
        try:
            html_da = _http_get(d["api_url"])
            by_slug = parse_lmarena_webdev(html_da)
            for mk, slugs in LMARENA_MODEL_SLUGS.items():
                for slug in slugs:
                    v = by_slug.get(slug)
                    if v is not None:
                        site_map.setdefault(mk, {})[d["key"]] = round(float(v), 1)
                        break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"lmarena {d['key']}: {type(exc).__name__}: {str(exc)[:120]}")
    # SuperCLUE 中文 + DesignArena 设计（第二/第三来源）
    try:
        html_sc = _http_get("https://www.datalearner.com/benchmarks/superclue")
        by_name = parse_superclue(html_sc)
        for mk, names in SUPERCLUE_NAMES.items():
            for nm in names:
                if by_name.get(nm) is not None:
                    site_map.setdefault(mk, {})["cn"] = round(float(by_name[nm]), 1)
                    break
    except Exception as exc:  # noqa: BLE001
        errors.append(f"superclue cn: {type(exc).__name__}: {str(exc)[:120]}")
    try:
        da_doc = _http_json("https://intelligence.ai/api/leaderboard?arenaType=models&category=website")
        by_id = parse_design_arena(da_doc)
        for mk, ids in DESIGN_ARENA_IDS.items():
            for mid in ids:
                if by_id.get(mid) is not None:
                    site_map.setdefault(mk, {})["design"] = round(float(by_id[mid]), 1)
                    break
    except Exception as exc:  # noqa: BLE001
        errors.append(f"designarena design: {type(exc).__name__}: {str(exc)[:120]}")
    if not site_map:
        # 抓取失败时沿用旧值，避免把 webdev 维度擦成 null
        for mk, m in old_models.items():
            ds = {d["key"]: (m.get("scores") or {}).get(d["key"]) for d in LMARENA_DIMS}
            if any(v is not None for v in ds.values()):
                site_map[mk] = {k: v for k, v in ds.items() if v is not None}
    models_out: list[dict[str, Any]] = []
    for mk, info in MODELS.items():
        try:
            html = _http_get(f"https://artificialanalysis.ai/models/{info['slug']}")
            parsed = parse_model_html(html)
            rec = compute_record(mk, parsed, site_scores=site_map.get(mk))
            if all(v is None for v in (rec.get("evals") or {}).values()):
                raise RuntimeError("页面未解析到任何评测分（可能页面结构变化）")
            models_out.append(rec)
            updated.append(mk)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{mk}: {type(exc).__name__}: {str(exc)[:160]}")
            if mk in old_models:
                models_out.append(old_models[mk])
            else:
                models_out.append(compute_record(mk, {"raw": {}, "index_official": None}, site_scores=site_map.get(mk)))
    if not updated:
        res = {"ok": False, "ts": _now_iso(), "errors": errors, "updated": 0}
        try:
            _atomic_write_json(LAST_REFRESH_PATH, res)
        except Exception:  # noqa: BLE001
            pass
        return res

    aa_doc = {
        "generated_at": _now_iso(),
        "source": "Artificial Analysis Intelligence Index v5.1.1",
        "source_url": "https://artificialanalysis.ai/methodology/intelligence-benchmarking",
        "snapshot_date": _now_iso()[:10],
        "dimension_note": "维度 = Artificial Analysis Intelligence Index v5.1.1 的 9 项官方评测（0-100；AA-Briefcase Elo 按官方公式 "
                          "clamp((Elo-500)/2000)×100 归一；AA-Omniscience 取 Accuracy 10% + Non-Hallucination 5% 加权）。"
                          "综合指数为官方权重（15/5/5/15/10/15/10/15/10）加权。",
        "dimensions": DIMENSIONS,
        "categories": CATEGORIES,
        "models": models_out,
    }
    old_matrix: dict[str, Any] = {}
    if MATRIX_PUBLIC_PATH.is_file():
        try:
            old_matrix = json.loads(MATRIX_PUBLIC_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            old_matrix = {}
    _atomic_write_json(AA_DIMENSIONS_PATH, aa_doc)
    _atomic_write_json(MATRIX_PUBLIC_PATH, _build_matrix(aa_doc, old_matrix))
    res = {"ok": True, "ts": aa_doc["generated_at"], "updated": len(updated),
           "errors": errors, "models": updated}
    try:
        _atomic_write_json(LAST_REFRESH_PATH, res)
    except Exception:  # noqa: BLE001
        pass
    return res


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "--auto"
    out = refresh(force=(mode == "--force"))
    print(json.dumps(out, ensure_ascii=False))
